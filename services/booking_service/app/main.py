"""FastAPI application for authenticated Booking Service workflows."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import cast
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from .api.chat_routes import router as chat_router
from .api.routes import router
from .clients.auth_service import AuthServiceClient
from .clients.catalog import CatalogClient
from .clients.payment import PaymentClient
from .core.config import get_settings
from .core.errors import BookingError, DependencyUnavailable
from .db.session import get_engine

SERVICE_NAME = "booking-service"
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Open shared HTTP clients for Auth, Catalog, and Payment APIs."""
    settings = get_settings()
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.dependency_timeout_seconds),
        follow_redirects=False,
    )
    application.state.auth_service_client = AuthServiceClient(
        settings.auth_base_url, http_client
    )
    application.state.catalog_client = CatalogClient(
        settings.catalog_base_url, http_client
    )
    application.state.payment_client = PaymentClient(
        settings.payment_base_url, http_client
    )
    try:
        yield
    finally:
        await http_client.aclose()


app = FastAPI(
    title=SERVICE_NAME,
    version="1.0.0",
    description="Authenticated travel booking quotes and lifecycle management.",
    lifespan=lifespan,
)


@app.middleware("http")
async def correlation_id_middleware(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Attach and propagate a valid UUID correlation ID."""
    supplied_id = request.headers.get("X-Correlation-ID", "")
    try:
        correlation_id = str(UUID(supplied_id)) if supplied_id else str(uuid4())
    except ValueError:
        correlation_id = str(uuid4())
    request.state.correlation_id = correlation_id
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id
    return response


def _error_response(
    request: Request,
    code: str,
    message: str,
    status_code: int,
    details: Mapping[str, object] | list[dict[str, object]] | None = None,
) -> JSONResponse:
    """Return a safe error envelope with correlation metadata."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
                "correlation_id": getattr(
                    request.state, "correlation_id", str(uuid4())
                ),
            }
        },
    )


@app.exception_handler(BookingError)
async def booking_error_handler(request: Request, exc: BookingError) -> JSONResponse:
    """Map expected workflow failures into the shared error response."""
    return _error_response(request, exc.code, exc.message, exc.status_code)


@app.exception_handler(DependencyUnavailable)
async def dependency_error_handler(
    request: Request, _exc: DependencyUnavailable
) -> JSONResponse:
    """Hide raw downstream details and return a stable dependency error."""
    return _error_response(
        request,
        "DEPENDENCY_UNAVAILABLE",
        "A required booking service is not available.",
        503,
    )


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Normalize framework HTTP errors into the project error format."""
    detail: dict[str, object] = (
        cast(dict[str, object], exc.detail) if isinstance(exc.detail, dict) else {}
    )
    raw_code = detail.get("code", "INTERNAL_ERROR")
    raw_message = detail.get("message", "The request could not be completed.")
    code = raw_code if isinstance(raw_code, str) else "INTERNAL_ERROR"
    message = (
        raw_message
        if isinstance(raw_message, str)
        else "The request could not be completed."
    )
    if code == "INTERNAL_ERROR":
        code = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "CONFLICT",
            422: "VALIDATION_ERROR",
            503: "DEPENDENCY_UNAVAILABLE",
        }.get(exc.status_code, code)
    response = _error_response(request, code, message, exc.status_code)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return validation locations without echoing submitted PII or tokens."""
    errors = cast(list[dict[str, object]], exc.errors())
    details = [
        {"loc": error.get("loc", ()), "msg": error.get("msg", "Invalid value")}
        for error in errors
    ]
    return _error_response(
        request, "VALIDATION_ERROR", "The request is invalid.", 422, details
    )


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(
    request: Request, exc: SQLAlchemyError
) -> JSONResponse:
    """Log safe database diagnostics without exposing SQL or bound values."""
    original = exc.orig if isinstance(exc, DBAPIError) else None
    sqlstate = getattr(original, "sqlstate", None) or getattr(
        original, "pgcode", None
    )
    diagnostic = getattr(original, "diag", None)
    constraint = getattr(diagnostic, "constraint_name", None)
    table = getattr(diagnostic, "table_name", None)
    column = getattr(diagnostic, "column_name", None)
    logger.error(
        "Booking Service database operation failed "
        "correlation_id=%s error_type=%s sqlstate=%s constraint=%s table=%s column=%s",
        getattr(request.state, "correlation_id", "unknown"),
        type(exc).__name__,
        sqlstate,
        constraint,
        table,
        column,
    )
    return _error_response(
        request,
        "DEPENDENCY_UNAVAILABLE",
        "The booking database is not available.",
        503,
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log only an exception class and return a safe generic response."""
    logger.error("Unexpected Booking Service error: %s", type(exc).__name__)
    return _error_response(
        request, "INTERNAL_ERROR", "An unexpected error occurred.", 500
    )


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    """Report that the Booking process is running."""
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready", tags=["health"], response_model=None)
async def readiness(request: Request) -> JSONResponse:
    """Require PostgreSQL and all synchronous service dependencies."""
    try:
        with get_engine().connect() as connection:
            _ = connection.execute(text("SELECT 1"))
    except SQLAlchemyError, ValueError:
        return _error_response(
            request, "DEPENDENCY_UNAVAILABLE", "Booking database is unavailable.", 503
        )
    correlation_id = request.state.correlation_id
    auth_client: AuthServiceClient = request.app.state.auth_service_client
    catalog_client: CatalogClient = request.app.state.catalog_client
    payment_client: PaymentClient = request.app.state.payment_client
    if not await auth_client.check_ready():
        return _error_response(
            request, "DEPENDENCY_UNAVAILABLE", "Auth Service is unavailable.", 503
        )
    if not await catalog_client.check_ready(correlation_id):
        return _error_response(
            request, "DEPENDENCY_UNAVAILABLE", "Catalog Service is unavailable.", 503
        )
    if not await payment_client.check_ready():
        return _error_response(
            request, "DEPENDENCY_UNAVAILABLE", "Payment Service is unavailable.", 503
        )
    return JSONResponse(
        status_code=200, content={"status": "ready", "service": SERVICE_NAME}
    )


app.include_router(router)
app.include_router(chat_router)
