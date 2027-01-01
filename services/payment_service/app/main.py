"""FastAPI application for the mock-only Payment Service."""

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
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from .api.routes import router
from .clients.auth_service import AuthServiceClient
from .core.config import get_settings
from .db.session import get_engine
from .services.payment_processing import PaymentOperationError

SERVICE_NAME = "payment-service"
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage the pooled Auth Service introspection client."""
    http_client = httpx.AsyncClient(timeout=httpx.Timeout(5.0), follow_redirects=False)
    application.state.auth_service_client = AuthServiceClient(
        get_settings().auth_base_url, http_client
    )
    try:
        yield
    finally:
        await http_client.aclose()


app = FastAPI(
    title=SERVICE_NAME,
    version="1.0.0",
    description="Mock-only payment authorization, promotional credits, and refunds.",
    lifespan=lifespan,
)


@app.middleware("http")
async def correlation_id_middleware(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Attach a valid UUID correlation ID to each request and response."""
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
    """Return the project's safe, correlated API error envelope."""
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


@app.exception_handler(PaymentOperationError)
async def payment_error_handler(
    request: Request, exc: PaymentOperationError
) -> JSONResponse:
    """Map safe domain failures to the common error shape."""
    return _error_response(request, exc.code, exc.message, exc.status_code)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail: dict[str, object] = (
        cast(dict[str, object], exc.detail) if isinstance(exc.detail, dict) else {}
    )
    code_value = detail.get("code", "INTERNAL_ERROR")
    message_value = detail.get("message", "The request could not be completed.")
    code = code_value if isinstance(code_value, str) else "INTERNAL_ERROR"
    message = (
        message_value
        if isinstance(message_value, str)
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
    """Return validation locations/messages without echoing sensitive input."""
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
    request: Request, _exc: SQLAlchemyError
) -> JSONResponse:
    logger.error("Payment Service database operation failed")
    return _error_response(
        request,
        "DEPENDENCY_UNAVAILABLE",
        "The payment database is not available.",
        503,
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unexpected Payment Service error: %s", type(exc).__name__)
    return _error_response(
        request, "INTERNAL_ERROR", "An unexpected error occurred.", 500
    )


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    """Report that the Payment Service process is running."""
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready", tags=["health"], response_model=None)
async def readiness(request: Request) -> JSONResponse:
    """Require the owned database and Auth token-validation service."""
    try:
        with get_engine().connect() as connection:
            _ = connection.execute(text("SELECT 1"))
    except SQLAlchemyError, ValueError:
        return _error_response(
            request,
            "DEPENDENCY_UNAVAILABLE",
            "The payment database is not available.",
            503,
        )
    auth_client: AuthServiceClient = request.app.state.auth_service_client
    if not await auth_client.check_ready():
        return _error_response(
            request,
            "DEPENDENCY_UNAVAILABLE",
            "The authentication service is not available.",
            503,
        )
    return JSONResponse(
        status_code=200, content={"status": "ready", "service": SERVICE_NAME}
    )


app.include_router(router)
