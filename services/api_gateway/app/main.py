"""API Gateway reverse proxies for Search and User Services."""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Protocol, cast
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response as StarletteResponse

SERVICE_NAME = "api-gateway"
AUTH_SERVICE_URL = os.environ.get(
    "AUTH_SERVICE_URL", "http://auth-service:8000"
).rstrip("/")
CATALOG_SERVICE_URL = os.environ.get(
    "CATALOG_SERVICE_URL", "http://catalog-service:8000"
).rstrip("/")
SEARCH_SERVICE_URL = os.environ.get(
    "SEARCH_SERVICE_URL", "http://search-service:8000"
).rstrip("/")
USER_SERVICE_URL = os.environ.get(
    "USER_SERVICE_URL", "http://user-service:8000"
).rstrip("/")
PAYMENT_SERVICE_URL = os.environ.get(
    "PAYMENT_SERVICE_URL", "http://payment-service:8000"
).rstrip("/")
BOOKING_SERVICE_URL = os.environ.get(
    "BOOKING_SERVICE_URL", "http://booking-service:8000"
).rstrip("/")
logger = logging.getLogger(__name__)
SEARCH_SERVICE_TIMEOUT_SECONDS = 90.0


class GatewayState(Protocol):
    auth_http_client: httpx.AsyncClient
    catalog_http_client: httpx.AsyncClient
    search_http_client: httpx.AsyncClient
    user_http_client: httpx.AsyncClient
    payment_http_client: httpx.AsyncClient
    booking_http_client: httpx.AsyncClient


class GatewayApplication(Protocol):
    state: GatewayState


class GatewayRequestState(Protocol):
    correlation_id: str


def _gateway_state(request: Request) -> GatewayState:
    return cast(GatewayApplication, request.app).state


def _correlation_id(request: Request) -> str:
    return cast(GatewayRequestState, cast(object, request.state)).correlation_id


def _gateway_client(request: Request, client_name: str) -> httpx.AsyncClient:
    state = _gateway_state(request)
    if client_name == "auth_http_client":
        return state.auth_http_client
    if client_name == "catalog_http_client":
        return state.catalog_http_client
    if client_name == "search_http_client":
        return state.search_http_client
    if client_name == "user_http_client":
        return state.user_http_client
    if client_name == "payment_http_client":
        return state.payment_http_client
    if client_name == "booking_http_client":
        return state.booking_http_client
    raise ValueError(f"Unknown gateway client: {client_name}")


def _as_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    entries = cast(dict[object, object], value)
    result: dict[str, object] = {}
    for key, nested in entries.items():
        if isinstance(key, str):
            result[key] = nested
    return result


def _as_list(value: object) -> list[object]:
    if not isinstance(value, list):
        return []
    items = cast(list[object], value)
    return list(items)


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncGenerator[None]:
    """Create pooled HTTP clients for upstream service requests."""
    timeout = httpx.Timeout(15.0)
    application.state.auth_http_client = httpx.AsyncClient(
        timeout=timeout, follow_redirects=False
    )
    application.state.catalog_http_client = httpx.AsyncClient(
        timeout=timeout, follow_redirects=False
    )
    application.state.search_http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(SEARCH_SERVICE_TIMEOUT_SECONDS), follow_redirects=False
    )
    application.state.user_http_client = httpx.AsyncClient(
        timeout=timeout, follow_redirects=False
    )
    application.state.payment_http_client = httpx.AsyncClient(
        timeout=timeout, follow_redirects=False
    )
    application.state.booking_http_client = httpx.AsyncClient(
        timeout=timeout, follow_redirects=False
    )
    try:
        yield
    finally:
        await application.state.auth_http_client.aclose()
        await application.state.catalog_http_client.aclose()
        await application.state.search_http_client.aclose()
        await application.state.user_http_client.aclose()
        await application.state.payment_http_client.aclose()
        await application.state.booking_http_client.aclose()


app = FastAPI(
    title=SERVICE_NAME,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
CORS_ALLOWED_ORIGINS = tuple(
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOWED_ORIGINS", "http://localhost:4200"
    ).split(",")
    if origin.strip()
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(CORS_ALLOWED_ORIGINS),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Idempotency-Key",
        "X-Correlation-ID",
    ],
    expose_headers=["X-Correlation-ID", "Idempotent-Replay"],
)


@app.middleware("http")
async def correlation_id_middleware(
    request: Request, call_next: RequestResponseEndpoint
) -> StarletteResponse:
    """Attach a valid UUID correlation ID to gateway responses."""
    supplied_id = request.headers.get("X-Correlation-ID", "")
    try:
        correlation_id = str(UUID(supplied_id)) if supplied_id else str(uuid4())
    except ValueError:
        correlation_id = str(uuid4())
    cast(
        GatewayRequestState, cast(object, request.state)
    ).correlation_id = correlation_id
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id
    return response


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    return {"status": "alive", "service": SERVICE_NAME}


@app.get("/health/ready", tags=["health"])
def readiness() -> dict[str, str]:
    return {"status": "ready", "service": SERVICE_NAME}


@app.get("/docs", include_in_schema=False)
def consolidated_docs() -> HTMLResponse:
    """Serve one Swagger UI for the merged Travel App API schema."""
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title="Travel App API Documentation",
    )


_DOC_SERVICES: dict[str, tuple[str, str]] = {
    "auth": (AUTH_SERVICE_URL, "auth_http_client"),
    "catalog": (CATALOG_SERVICE_URL, "catalog_http_client"),
    "search": (SEARCH_SERVICE_URL, "search_http_client"),
    "user": (USER_SERVICE_URL, "user_http_client"),
    "booking": (BOOKING_SERVICE_URL, "booking_http_client"),
    "payment": (PAYMENT_SERVICE_URL, "payment_http_client"),
}
_HTTP_OPERATIONS = {"get", "put", "post", "delete", "options", "head", "patch", "trace"}


def _rewrite_refs(
    value: object, service: str, names: dict[str, dict[str, str]]
) -> object:
    if isinstance(value, dict):
        rewritten: dict[str, object] = {}
        for key, nested in _as_object(cast(object, value)).items():
            if key == "$ref" and isinstance(nested, str):
                parts = nested.split("/")
                if len(parts) >= 4 and parts[1] == "components":
                    category, name = parts[2], parts[3]
                    parts[3] = names.get(category, {}).get(name, f"{service}_{name}")
                    rewritten[key] = "/".join(parts)
                else:
                    rewritten[key] = nested
            elif key == "operationId" and isinstance(nested, str):
                rewritten[key] = f"{service}_{nested}"
            else:
                rewritten[key] = _rewrite_refs(nested, service, names)
        return rewritten
    if isinstance(value, list):
        return [
            _rewrite_refs(item, service, names)
            for item in _as_list(cast(object, value))
        ]
    return value


def _rewrite_security(
    requirements: object, service: str, scheme_names: dict[str, str]
) -> object:
    if not isinstance(requirements, list):
        return requirements
    rewritten: list[object] = []
    for requirement in _as_list(cast(object, requirements)):
        if not isinstance(requirement, dict):
            rewritten.append(requirement)
            continue
        rewritten.append(
            {
                scheme_names.get(name, f"{service}_{name}"): scopes
                for name, scopes in _as_object(cast(object, requirement)).items()
            }
        )
    return rewritten


def merge_openapi_schemas(
    gateway_schema: dict[str, object],
    service_schemas: list[tuple[str, dict[str, object]]],
) -> dict[str, object]:
    """Merge service OpenAPI documents while namespacing reusable components."""
    merged: dict[str, object] = {
        **gateway_schema,
        "info": {
            "title": "Travel App API",
            "version": "1.0.0",
            "description": "Unified API documentation for all Travel App services.",
        },
        "servers": [{"url": "/"}],
        "paths": _as_object(gateway_schema.get("paths")),
        "tags": _as_list(gateway_schema.get("tags")),
        "components": _as_object(gateway_schema.get("components")),
    }
    merged_components = _as_object(merged.get("components"))
    merged_paths = _as_object(merged.get("paths"))
    tags_by_name: dict[str, dict[str, object]] = {}
    for tag_value in _as_list(merged.get("tags")):
        if not isinstance(tag_value, dict):
            continue
        tag = _as_object(cast(object, tag_value))
        name = tag.get("name")
        if isinstance(name, str):
            tags_by_name[name] = tag

    for service, schema in service_schemas:
        components = _as_object(schema.get("components"))
        component_names: dict[str, dict[str, str]] = {}
        for category, definitions_value in components.items():
            if not isinstance(definitions_value, dict):
                continue
            definitions = _as_object(cast(object, definitions_value))
            component_names[category] = {
                name: f"{service}_{name}" for name in definitions
            }
        scheme_names = component_names.get("securitySchemes", {})

        for category, definitions_value in components.items():
            if not isinstance(definitions_value, dict):
                continue
            definitions = _as_object(cast(object, definitions_value))
            target = _as_object(merged_components.get(category))
            for name, definition in definitions.items():
                target[component_names[category][name]] = _rewrite_refs(
                    definition, service, component_names
                )
            merged_components[category] = target

        for tag_value in _as_list(schema.get("tags")):
            if not isinstance(tag_value, dict):
                continue
            tag = _as_object(cast(object, tag_value))
            name = tag.get("name")
            if not isinstance(name, str):
                continue
            tag_name = f"{service.title()} - {name}"
            tags_by_name[tag_name] = {**tag, "name": tag_name}

        paths = _as_object(schema.get("paths"))
        for path, path_item_value in paths.items():
            if path in {"/health/live", "/health/ready"}:
                continue
            if service == "catalog" and path.startswith(
                "/api/v1/booking-reservations"
            ):
                continue
            if not isinstance(path_item_value, dict):
                continue
            rewritten_item = _as_object(
                _rewrite_refs(cast(object, path_item_value), service, component_names)
            )
            for method, operation_value in rewritten_item.items():
                if method not in _HTTP_OPERATIONS or not isinstance(
                    operation_value, dict
                ):
                    continue
                operation = _as_object(cast(object, operation_value))
                operation_tags = operation.get("tags")
                if isinstance(operation_tags, list):
                    operation["tags"] = [
                        f"{service.title()} - {tag}"
                        for tag in _as_list(cast(object, operation_tags))
                        if isinstance(tag, str)
                    ]
                if "security" in operation:
                    operation["security"] = _rewrite_security(
                        operation["security"], service, scheme_names
                    )
                elif "security" in schema:
                    operation["security"] = _rewrite_security(
                        schema["security"], service, scheme_names
                    )
                rewritten_item[method] = operation
            target = _as_object(merged_paths.get(path))
            target.update(rewritten_item)
            merged_paths[path] = target

    merged["components"] = merged_components
    merged["paths"] = merged_paths
    merged["tags"] = list(tags_by_name.values())
    return merged


@app.get("/openapi.json", include_in_schema=False)
async def consolidated_openapi(request: Request) -> Response:
    """Fetch and merge all backend schemas for the single Swagger page."""
    service_schemas: list[tuple[str, dict[str, object]]] = []
    for service, (service_url, client_name) in _DOC_SERVICES.items():
        client = _gateway_client(request, client_name)
        try:
            upstream = await client.get(f"{service_url}/openapi.json")
        except httpx.RequestError:
            logger.warning("OpenAPI schema fetch failed for %s", service)
            return _dependency_error(
                request, f"The {service} API schema is not available."
            )
        if upstream.status_code != 200:
            return _dependency_error(
                request, f"The {service} API schema is not available."
            )
        service_schemas.append(
            (service, _as_object(cast(object, upstream.json())))
        )

    gateway_schema = _as_object(cast(object, app.openapi()))
    return JSONResponse(content=merge_openapi_schemas(gateway_schema, service_schemas))


@app.get("/openapi/{service}.json", include_in_schema=False)
async def proxied_openapi(service: str, request: Request) -> Response:
    """Fetch a service schema and adapt it for same-origin Gateway requests."""
    definition = _DOC_SERVICES.get(service)
    if definition is None:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})

    service_url, client_name = definition
    client = _gateway_client(request, client_name)
    try:
        upstream = await client.get(f"{service_url}/openapi.json")
    except httpx.RequestError:
        logger.warning("OpenAPI schema fetch failed for %s", service)
        return _dependency_error(request, f"The {service} API schema is not available.")

    if upstream.status_code != 200:
        return Response(
            content=upstream.content,
            status_code=upstream.status_code,
            media_type=cast(
                str, upstream.headers.get("content-type", "application/json")
            ),
        )

    schema = _as_object(cast(object, upstream.json()))
    schema["servers"] = [{"url": "/"}]
    paths = _as_object(schema.get("paths"))
    schema["paths"] = {
        path: path_item
        for path, path_item in paths.items()
        if path not in {"/health/live", "/health/ready"}
        and not (
            service == "catalog" and path.startswith("/api/v1/booking-reservations")
        )
    }
    return JSONResponse(content=schema)


@app.api_route(
    "/api/v1/auth",
    methods=["GET", "POST", "PATCH", "DELETE"],
    include_in_schema=False,
)
@app.api_route(
    "/api/v1/auth/{path:path}",
    methods=["GET", "POST", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def proxy_auth(request: Request, path: str = "") -> Response:
    """Forward Auth calls through the Gateway for the unified API docs."""
    upstream_url = f"{AUTH_SERVICE_URL}/api/v1/auth"
    if path:
        upstream_url = f"{upstream_url}/{path}"
    if request.url.query:
        upstream_url = f"{upstream_url}?{request.url.query}"
    headers = {
        "Accept": request.headers.get("Accept", "application/json"),
        "X-Correlation-ID": _correlation_id(request),
    }
    for header_name in ("Authorization", "Content-Type"):
        header_value = request.headers.get(header_name)
        if header_value is not None:
            headers[header_name] = header_value
    client = _gateway_state(request).auth_http_client
    try:
        upstream = await client.request(
            request.method,
            upstream_url,
            headers=headers,
            content=await request.body(),
        )
    except httpx.RequestError:
        logger.warning("Auth Service proxy request failed")
        return _dependency_error(request, "The auth service is not available.")
    return _upstream_response(upstream, request)


@app.api_route("/api/v1/search", methods=["GET"], include_in_schema=False)
@app.api_route("/api/v1/search/{path:path}", methods=["GET"])
async def proxy_search(request: Request, path: str = "") -> Response:
    """Forward Search routes while preserving query and correlation headers."""
    client = _gateway_state(request).search_http_client
    upstream_url = f"{SEARCH_SERVICE_URL}/api/v1/search"
    if path:
        upstream_url = f"{upstream_url}/{path}"
    if request.url.query:
        upstream_url = f"{upstream_url}?{request.url.query}"

    try:
        upstream = await client.get(
            upstream_url,
            headers={
                "Accept": request.headers.get("Accept", "application/json"),
                "X-Correlation-ID": _correlation_id(request),
            },
        )
    except httpx.RequestError:
        logger.warning("Search Service proxy request failed")
        return _dependency_error(request, "The search service is not available.")

    return _upstream_response(upstream, request)


@app.api_route(
    "/api/v1/user/{path:path}",
    methods=["GET", "POST", "PATCH", "DELETE"],
    include_in_schema=False,
)
async def proxy_user(request: Request, path: str) -> Response:
    """Forward authenticated user operations to the User Service."""
    client = _gateway_state(request).user_http_client
    upstream_url = f"{USER_SERVICE_URL}/api/v1/user/{path}"
    if request.url.query:
        upstream_url = f"{upstream_url}?{request.url.query}"
    headers = {
        "Accept": request.headers.get("Accept", "application/json"),
        "X-Correlation-ID": _correlation_id(request),
    }
    authorization = request.headers.get("Authorization")
    if authorization is not None:
        headers["Authorization"] = authorization
    content_type = request.headers.get("Content-Type")
    if content_type is not None:
        headers["Content-Type"] = content_type
    try:
        upstream = await client.request(
            request.method,
            upstream_url,
            headers=headers,
            content=await request.body(),
        )
    except httpx.RequestError:
        logger.warning("User Service proxy request failed")
        return _dependency_error(request, "The user service is not available.")
    return _upstream_response(upstream, request)


@app.api_route("/api/v1/bookings", methods=["GET", "POST"], include_in_schema=False)
@app.api_route(
    "/api/v1/bookings/{path:path}",
    methods=["GET", "POST", "PATCH"],
    include_in_schema=False,
)
async def proxy_booking(request: Request, path: str = "") -> Response:
    """Forward booking lifecycle requests with auth and idempotency metadata."""
    client = _gateway_state(request).booking_http_client
    upstream_url = f"{BOOKING_SERVICE_URL}/api/v1/bookings"
    if path:
        upstream_url = f"{upstream_url}/{path}"
    if request.url.query:
        upstream_url = f"{upstream_url}?{request.url.query}"
    headers = {
        "Accept": request.headers.get("Accept", "application/json"),
        "X-Correlation-ID": _correlation_id(request),
    }
    for header_name in ("Authorization", "Content-Type", "Idempotency-Key"):
        header_value = request.headers.get(header_name)
        if header_value is not None:
            headers[header_name] = header_value
    try:
        upstream = await client.request(
            request.method,
            upstream_url,
            headers=headers,
            content=await request.body(),
        )
    except httpx.RequestError:
        logger.warning("Booking Service proxy request failed")
        return _dependency_error(request, "The booking service is not available.")
    return _upstream_response(upstream, request)


@app.api_route("/api/v1/chat", methods=["POST"], include_in_schema=False)
async def proxy_chat(request: Request) -> Response:
    """Forward authenticated booking-assistant messages to Booking Service."""
    client = _gateway_state(request).booking_http_client
    upstream_url = f"{BOOKING_SERVICE_URL}/api/v1/chat"
    headers = {
        "Accept": request.headers.get("Accept", "application/json"),
        "X-Correlation-ID": _correlation_id(request),
    }
    for header_name in ("Authorization", "Content-Type"):
        header_value = request.headers.get(header_name)
        if header_value is not None:
            headers[header_name] = header_value
    try:
        upstream = await client.request(
            request.method,
            upstream_url,
            headers=headers,
            content=await request.body(),
        )
    except httpx.RequestError:
        logger.warning("Booking Service chat proxy request failed")
        return _dependency_error(request, "The booking service is not available.")
    return _upstream_response(upstream, request)


@app.api_route(
    "/api/v1/payments/{path:path}",
    methods=["GET", "POST"],
    include_in_schema=False,
)
async def proxy_payment(request: Request, path: str) -> Response:
    """Forward payment requests with identity and idempotency metadata intact."""
    client = _gateway_state(request).payment_http_client
    upstream_url = f"{PAYMENT_SERVICE_URL}/api/v1/payments/{path}"
    if request.url.query:
        upstream_url = f"{upstream_url}?{request.url.query}"
    headers = {
        "Accept": request.headers.get("Accept", "application/json"),
        "X-Correlation-ID": _correlation_id(request),
    }
    for header_name in ("Authorization", "Content-Type", "Idempotency-Key"):
        header_value = request.headers.get(header_name)
        if header_value is not None:
            headers[header_name] = header_value
    try:
        upstream = await client.request(
            request.method,
            upstream_url,
            headers=headers,
            content=await request.body(),
        )
    except httpx.RequestError:
        logger.warning("Payment Service proxy request failed")
        return _dependency_error(request, "The payment service is not available.")
    return _upstream_response(upstream, request)


_CATALOG_PUBLIC_PREFIXES = {
    "airports",
    "booking-items",
    "flights",
    "holidays",
    "hotels",
    "promotions",
}


@app.api_route("/api/v1/{path:path}", methods=["GET"], include_in_schema=False)
async def proxy_catalog(request: Request, path: str) -> Response:
    """Forward public Catalog reads without exposing private reservation routes."""
    if path.split("/", maxsplit=1)[0] not in _CATALOG_PUBLIC_PREFIXES:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})

    upstream_url = f"{CATALOG_SERVICE_URL}/api/v1/{path}"
    if request.url.query:
        upstream_url = f"{upstream_url}?{request.url.query}"
    headers = {
        "Accept": request.headers.get("Accept", "application/json"),
        "X-Correlation-ID": _correlation_id(request),
    }
    authorization = request.headers.get("Authorization")
    if authorization is not None:
        headers["Authorization"] = authorization
    client = _gateway_state(request).catalog_http_client
    try:
        upstream = await client.get(upstream_url, headers=headers)
    except httpx.RequestError:
        logger.warning("Catalog Service proxy request failed")
        return _dependency_error(request, "The catalog service is not available.")
    return _upstream_response(upstream, request)


def _upstream_response(upstream: httpx.Response, request: Request) -> Response:
    headers = {
        "X-Correlation-ID": _correlation_id(request),
        "Content-Type": upstream.headers.get("content-type", "application/json"),
    }
    replay_header = cast(str | None, upstream.headers.get("Idempotent-Replay"))
    if replay_header is not None:
        headers["Idempotent-Replay"] = replay_header
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=headers,
    )


def _dependency_error(request: Request, message: str) -> JSONResponse:
    correlation_id = _correlation_id(request)
    return JSONResponse(
        status_code=503,
        headers={"X-Correlation-ID": correlation_id},
        content={
            "error": {
                "code": "DEPENDENCY_UNAVAILABLE",
                "message": message,
                "details": {},
                "correlation_id": correlation_id,
            }
        },
    )
