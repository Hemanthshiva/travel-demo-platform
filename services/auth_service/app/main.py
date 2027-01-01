"""FastAPI application for the Auth Service."""

from collections.abc import Mapping
from typing import cast
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from services.auth_service.app.api.routes import router
from services.auth_service.app.core.auth import AuthError
from services.auth_service.app.db.session import get_engine

SERVICE_NAME = "auth-service"
app = FastAPI(title=SERVICE_NAME, version="1.0.0")


@app.middleware("http")
async def correlation_id_middleware(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    supplied_id = request.headers.get("X-Correlation-ID", "")
    try:
        correlation_id = str(uuid4() if not supplied_id else UUID(supplied_id))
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


@app.exception_handler(AuthError)
async def auth_error_handler(request: Request, exc: AuthError) -> JSONResponse:
    return _error_response(request, exc.code, exc.message, exc.status_code)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail: dict[str, object] = (
        cast(dict[str, object], exc.detail) if isinstance(exc.detail, dict) else {}
    )
    code_value = detail.get("code", "INTERNAL_ERROR")
    code = code_value if isinstance(code_value, str) else "INTERNAL_ERROR"
    if code == "INTERNAL_ERROR":
        code = {
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "CONFLICT",
            422: "VALIDATION_ERROR",
        }.get(exc.status_code, "INTERNAL_ERROR")
    message_value = detail.get("message", "The request could not be completed.")
    message = (
        message_value
        if isinstance(message_value, str)
        else "The request could not be completed."
    )
    response = _error_response(request, code, message, exc.status_code)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, _exc: Exception) -> JSONResponse:
    return _error_response(
        request,
        "INTERNAL_ERROR",
        "An unexpected error occurred.",
        500,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    error_details = cast(list[dict[str, object]], exc.errors())
    safe_errors = [
        {"loc": error.get("loc", ()), "msg": error.get("msg", "Invalid value")}
        for error in error_details
    ]
    return _error_response(
        request,
        "VALIDATION_ERROR",
        "The request is invalid.",
        422,
        safe_errors,
    )


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    """Report that the service process is running."""
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready", tags=["health"], response_model=None)
def readiness(request: Request) -> JSONResponse:
    """Report readiness only when the owned database is reachable."""
    try:
        with get_engine().connect() as connection:
            _ = connection.execute(text("SELECT 1"))
    except (SQLAlchemyError, ValueError):
        return _error_response(
            request,
            "DEPENDENCY_UNAVAILABLE",
            "The auth database is not available.",
            503,
        )
    return JSONResponse(
        status_code=200,
        content={"status": "ready", "service": SERVICE_NAME},
    )


app.include_router(router)
