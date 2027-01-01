"""FastAPI application for the User Service."""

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
from .clients.search_service import SearchServiceClient
from .core.config import get_settings
from .core.logging_config import configure_logging
from .db.session import get_engine

SERVICE_NAME = "user-service"
configure_logging()
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage the pooled client used to rerun saved searches."""
    http_client = httpx.AsyncClient(timeout=httpx.Timeout(15.0), follow_redirects=False)
    settings = get_settings()
    application.state.search_service_client = SearchServiceClient(
        settings.search_base_url, http_client
    )
    application.state.auth_service_client = AuthServiceClient(
        settings.auth_base_url, http_client
    )
    try:
        yield
    finally:
        await http_client.aclose()


app = FastAPI(
    title=SERVICE_NAME,
    version="1.0.0",
    description="Authenticated user profiles, preferences, and saved searches.",
    lifespan=lifespan,
)


@app.middleware("http")
async def correlation_id_middleware(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Attach a UUID correlation ID to every request and response."""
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
    """Build the documented safe API error envelope."""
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
    """Return safe validation details without echoing submitted values."""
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
    logger.error("User Service database operation failed")
    return _error_response(
        request,
        "DEPENDENCY_UNAVAILABLE",
        "The user database is not available.",
        503,
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unexpected User Service error: %s", type(exc).__name__)
    return _error_response(
        request, "INTERNAL_ERROR", "An unexpected error occurred.", 500
    )


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    """Report that the service process is running."""
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready", tags=["health"], response_model=None)
async def readiness(request: Request) -> JSONResponse:
    """Require both PostgreSQL and Search Service readiness."""
    try:
        with get_engine().connect() as connection:
            _ = connection.execute(text("SELECT 1"))
    except SQLAlchemyError, ValueError:
        return _error_response(
            request,
            "DEPENDENCY_UNAVAILABLE",
            "The user database is not available.",
            503,
        )
    search_client: SearchServiceClient = request.app.state.search_service_client
    if not await search_client.check_ready():
        return _error_response(
            request,
            "DEPENDENCY_UNAVAILABLE",
            "The search service is not available.",
            503,
        )
    return JSONResponse(
        status_code=200, content={"status": "ready", "service": SERVICE_NAME}
    )


app.include_router(router)
