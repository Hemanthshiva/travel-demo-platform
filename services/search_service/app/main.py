"""FastAPI application for the Search Service."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from typing import Protocol, cast
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from redis.asyncio import Redis
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from .api.routes import router
from .clients.catalog import CatalogClient, CatalogReader
from .clients.groq_client import GroqClient
from .core.cache import RedisJSONCache
from .core.config import settings
from .core.errors import (
    CatalogInvalidResponse,
    CatalogRejected,
    CatalogUnavailable,
)
from .core.logging_config import configure_logging

SERVICE_NAME = "search-service"
configure_logging()
logger = logging.getLogger(__name__)


class SearchState(Protocol):
    catalog_client: CatalogReader
    search_cache: RedisJSONCache
    groq_client: GroqClient | None


class SearchApplication(Protocol):
    state: SearchState


class SearchRequestState(Protocol):
    correlation_id: str


class RedisURLFactory(Protocol):
    def __call__(self, url: str, *, decode_responses: bool) -> Redis: ...


def _search_state(request: Request) -> SearchState:
    return cast(SearchApplication, cast(object, request.app)).state


def _correlation_id(request: Request) -> str:
    return cast(SearchRequestState, cast(object, request.state)).correlation_id


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None]:
    """Create and close shared Catalog HTTP and Redis clients."""
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.catalog_timeout_seconds),
        follow_redirects=False,
    )
    redis_from_url = cast(RedisURLFactory, cast(object, Redis.from_url))
    redis_client = redis_from_url(settings.redis_url, decode_responses=True)
    application.state.catalog_client = CatalogClient(
        settings.catalog_base_url, http_client
    )
    application.state.search_cache = RedisJSONCache(redis_client)
    application.state.groq_client = (
        GroqClient(settings.groq_api_key, settings.groq_model)
        if settings.groq_fallback_enabled and settings.groq_api_key
        else None
    )
    try:
        yield
    finally:
        if application.state.groq_client is not None:
            await application.state.groq_client.aclose()
        await http_client.aclose()
        await redis_client.aclose()


app = FastAPI(
    title=SERVICE_NAME,
    version="1.0.0",
    description="Validated, cached flight, hotel, holiday, and combined search.",
    lifespan=lifespan,
)


@app.middleware("http")
async def correlation_id_middleware(
    request: Request, call_next: RequestResponseEndpoint
) -> Response:
    """Propagate a valid UUID correlation identifier through every request."""
    supplied_id = request.headers.get("X-Correlation-ID", "")
    try:
        correlation_id = str(UUID(supplied_id)) if supplied_id else str(uuid4())
    except ValueError:
        correlation_id = str(uuid4())
    cast(
        SearchRequestState, cast(object, request.state)
    ).correlation_id = correlation_id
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
    """Build the safe shared API error envelope."""
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
                "correlation_id": _correlation_id(request),
            }
        },
    )


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Convert HTTP errors to the shared safe envelope."""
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
            404: "NOT_FOUND",
            422: "VALIDATION_ERROR",
        }.get(exc.status_code, code)
    response = _error_response(request, code, message, exc.status_code)
    if exc.headers:
        response.headers.update(exc.headers)
    return response


def _validation_details(errors: list[dict[str, object]]) -> list[dict[str, object]]:
    return [
        {"loc": error.get("loc", ()), "msg": error.get("msg", "Invalid value")}
        for error in errors
    ]


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return actionable request validation errors without raw input values."""
    errors = cast(list[dict[str, object]], exc.errors())
    return _error_response(
        request,
        "VALIDATION_ERROR",
        "The request is invalid.",
        422,
        _validation_details(errors),
    )


@app.exception_handler(ValidationError)
async def model_validation_error_handler(
    request: Request, exc: ValidationError
) -> JSONResponse:
    """Normalize Pydantic model errors raised while resolving query dependencies."""
    errors = cast(list[dict[str, object]], exc.errors())
    return _error_response(
        request,
        "VALIDATION_ERROR",
        "The request is invalid.",
        422,
        _validation_details(errors),
    )


@app.exception_handler(CatalogRejected)
async def catalog_rejected_handler(
    request: Request, _exc: CatalogRejected
) -> JSONResponse:
    """Report Catalog request rejection without hiding it behind AI fallback."""
    return _error_response(
        request,
        "CATALOG_REQUEST_REJECTED",
        "The catalog could not accept this search request.",
        502,
    )


@app.exception_handler(CatalogInvalidResponse)
async def catalog_invalid_response_handler(
    request: Request, _exc: CatalogInvalidResponse
) -> JSONResponse:
    """Report malformed Catalog data without returning generated substitutes."""
    return _error_response(
        request,
        "CATALOG_INVALID_RESPONSE",
        "The catalog returned an invalid response.",
        502,
    )


@app.exception_handler(CatalogUnavailable)
async def catalog_error_handler(
    request: Request, exc: CatalogUnavailable
) -> JSONResponse:
    """Report downstream failures without exposing internal URLs or payloads."""
    return _error_response(
        request,
        "DEPENDENCY_UNAVAILABLE",
        str(exc),
        503,
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, _exc: Exception) -> JSONResponse:
    """Hide unexpected implementation details from API clients."""
    logger.exception("Unexpected Search Service error")
    return _error_response(
        request,
        "INTERNAL_ERROR",
        "An unexpected error occurred.",
        500,
    )


@app.get("/health/live", tags=["health"])
async def liveness() -> dict[str, str]:
    """Report that the service process is running."""
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready", tags=["health"])
async def readiness(request: Request) -> JSONResponse:
    """Require both Redis and Catalog readiness before accepting traffic."""
    state = _search_state(request)
    cache = state.search_cache
    catalog = state.catalog_client
    correlation_id = _correlation_id(request)
    results = await asyncio.gather(
        cache.ping(),
        catalog.check_ready(correlation_id),
        return_exceptions=True,
    )
    redis_ready = results[0] is True
    catalog_ready = results[1] is True
    if not redis_ready or not catalog_ready:
        return _error_response(
            request,
            "DEPENDENCY_UNAVAILABLE",
            "Search dependencies are not ready.",
            503,
            {"redis": redis_ready, "catalog": catalog_ready},
        )
    return JSONResponse(
        status_code=200,
        content={"status": "ready", "service": SERVICE_NAME},
    )


app.include_router(router)
