"""Unified API documentation and same-origin Gateway proxy tests."""

from typing import cast

import httpx
import pytest
from httpx import ASGITransport, AsyncClient, MockTransport

import services.api_gateway.app.main as gateway


def _as_object(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AssertionError("Expected a JSON object")
    entries = cast(dict[object, object], value)
    return {key: item for key, item in entries.items() if isinstance(key, str)}


@pytest.mark.asyncio
async def test_docs_page_loads_the_merged_openapi_document() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=gateway.app),
        base_url="http://testserver",
    ) as client:
        response = await client.get("/docs")

    assert response.status_code == 200
    assert "Travel App API Documentation" in response.text
    assert (
        "url: &#x27;/openapi.json&#x27;" in response.text
        or "url: '/openapi.json'" in response.text
    )


@pytest.mark.asyncio
async def test_merged_openapi_contains_all_public_service_paths() -> None:
    public_paths = {
        "auth": "/api/v1/auth/login",
        "catalog": "/api/v1/airports",
        "search": "/api/v1/search/flights",
        "user": "/api/v1/user/profile",
        "booking": "/api/v1/bookings/quote",
        "payment": "/api/v1/payments/credits",
    }
    hosts = {
        "auth-service": "auth",
        "catalog-service": "catalog",
        "search-service": "search",
        "user-service": "user",
        "booking-service": "booking",
        "payment-service": "payment",
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        service = hosts[request.url.host]
        return httpx.Response(
            200,
            json={
                "openapi": "3.1.0",
                "info": {"title": service, "version": "1.0.0"},
                "paths": {
                    public_paths[service]: {
                        "get": {
                            "operationId": "get_item",
                            "tags": [service],
                            "security": [{"BearerAuth": []}],
                            "responses": {
                                "200": {
                                    "description": "Success",
                                    "content": {
                                        "application/json": {
                                            "schema": {
                                                "$ref": "#/components/schemas/Response"
                                            }
                                        }
                                    },
                                }
                            },
                        }
                    },
                    "/health/live": {"get": {"responses": {}}},
                    **(
                        {"/api/v1/booking-reservations": {"post": {}}}
                        if service == "catalog"
                        else {}
                    ),
                },
                "components": {
                    "schemas": {"Response": {"type": "object"}},
                    "securitySchemes": {
                        "BearerAuth": {"type": "http", "scheme": "bearer"}
                    },
                },
            },
        )

    client = AsyncClient(transport=MockTransport(handler))
    client_names = (
        "auth_http_client",
        "catalog_http_client",
        "search_http_client",
        "user_http_client",
        "payment_http_client",
        "booking_http_client",
    )
    for client_name in client_names:
        setattr(gateway.app.state, client_name, client)
    async with AsyncClient(
        transport=ASGITransport(app=gateway.app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.get("/openapi.json")
    await client.aclose()
    for client_name in client_names:
        delattr(gateway.app.state, client_name)

    assert response.status_code == 200
    schema = _as_object(cast(object, response.json()))
    info = _as_object(schema["info"])
    paths = _as_object(schema["paths"])
    assert info["title"] == "Travel App API"
    for path in public_paths.values():
        assert path in paths
    assert "/health/live" in paths
    assert "/api/v1/booking-reservations" not in paths
    booking_path = _as_object(paths["/api/v1/bookings/quote"])
    operation = _as_object(booking_path["get"])
    assert operation["operationId"] == "booking_get_item"
    assert operation["security"] == [{"booking_BearerAuth": []}]
    responses = _as_object(operation["responses"])
    success = _as_object(responses["200"])
    content = _as_object(success["content"])
    json_content = _as_object(content["application/json"])
    response_schema = _as_object(json_content["schema"])
    assert response_schema["$ref"] == "#/components/schemas/booking_Response"
    components = _as_object(schema["components"])
    component_schemas = _as_object(components["schemas"])
    assert "booking_Response" in component_schemas


@pytest.mark.asyncio
async def test_proxied_service_schema_uses_gateway_server_and_hides_health() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/openapi.json"
        return httpx.Response(
            200,
            json={
                "openapi": "3.1.0",
                "info": {"title": "auth-service", "version": "1.0.0"},
                "servers": [{"url": "http://auth-service:8000"}],
                "paths": {
                    "/health/live": {"get": {"responses": {}}},
                    "/api/v1/auth/login": {"post": {"responses": {}}},
                },
            },
        )

    client = AsyncClient(transport=MockTransport(handler))
    gateway.app.state.auth_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=gateway.app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.get("/openapi/auth.json")
    await client.aclose()
    del gateway.app.state.auth_http_client

    schema = _as_object(cast(object, response.json()))
    paths = _as_object(schema["paths"])
    assert response.status_code == 200
    assert schema["servers"] == [{"url": "/"}]
    assert "/health/live" not in paths
    assert "/api/v1/auth/login" in paths


@pytest.mark.asyncio
async def test_catalog_schema_excludes_private_reservation_routes() -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "openapi": "3.1.0",
                "info": {"title": "catalog-service", "version": "1.0.0"},
                "paths": {
                    "/api/v1/airports": {"get": {"responses": {}}},
                    "/api/v1/booking-reservations": {"post": {"responses": {}}},
                    "/health/ready": {"get": {"responses": {}}},
                },
            },
        )

    client = AsyncClient(transport=MockTransport(handler))
    gateway.app.state.catalog_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=gateway.app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.get("/openapi/catalog.json")
    await client.aclose()
    del gateway.app.state.catalog_http_client

    schema = _as_object(cast(object, response.json()))
    paths = _as_object(schema["paths"])
    assert response.status_code == 200
    assert "/api/v1/airports" in paths
    assert "/api/v1/booking-reservations" not in paths
    assert "/health/ready" not in paths


@pytest.mark.asyncio
async def test_gateway_forwards_auth_login() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/v1/auth/login"
        assert request.headers["x-correlation-id"]
        assert (
            request.read()
            == b'{"email":"demo@example.test","password":"test-password"}'
        )
        return httpx.Response(200, json={"access_token": "example"})

    client = AsyncClient(transport=MockTransport(handler))
    gateway.app.state.auth_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=gateway.app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.post(
            "/api/v1/auth/login",
            json={"email": "demo@example.test", "password": "test-password"},
        )
    await client.aclose()
    del gateway.app.state.auth_http_client

    assert response.status_code == 200
    assert response.json() == {"access_token": "example"}


@pytest.mark.asyncio
async def test_gateway_forwards_catalog_read_query() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/api/v1/airports"
        assert request.url.params["country"] == "GB"
        assert request.headers["x-correlation-id"]
        return httpx.Response(200, json={"items": [], "total": 0})

    client = AsyncClient(transport=MockTransport(handler))
    gateway.app.state.catalog_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=gateway.app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.get("/api/v1/airports?country=GB")
    await client.aclose()
    del gateway.app.state.catalog_http_client

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0}


@pytest.mark.asyncio
async def test_gateway_allows_local_angular_cors_preflight() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=gateway.app),
        base_url="http://testserver",
    ) as client:
        response = await client.options(
            "/api/v1/auth/login",
            headers={
                "Origin": "http://localhost:4200",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": (
                    "authorization,content-type,idempotency-key"
                ),
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:4200"
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "authorization" in response.headers["access-control-allow-headers"].lower()
