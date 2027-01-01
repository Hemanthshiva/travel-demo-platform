from importlib import import_module
from typing import Protocol, cast

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import create_engine


class ServiceAppModule(Protocol):
    app: FastAPI


class ReadySearchCache:
    async def ping(self) -> bool:
        return True


class ReadyCatalogClient:
    async def check_ready(self, _correlation_id: str) -> bool:
        return True


class ReadyUserSearchClient:
    async def check_ready(self) -> bool:
        return True


class ReadyPaymentAuthClient:
    async def check_ready(self) -> bool:
        return True


class ReadyOpenApiClient:
    async def get(self, _url: str) -> Response:
        return Response(
            200,
            json={
                "openapi": "3.1.0",
                "info": {"title": "test-service", "version": "1.0.0"},
                "paths": {},
            },
        )


SERVICE_MODULES = (
    ("api_gateway", "api-gateway"),
    ("auth_service", "auth-service"),
    ("catalog_service", "catalog-service"),
    ("search_service", "search-service"),
    ("user_service", "user-service"),
    ("booking_service", "booking-service"),
    ("payment_service", "payment-service"),
)


@pytest.fixture(params=SERVICE_MODULES)
def service_app(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> tuple[str, FastAPI]:
    module_name, service_name = cast(tuple[str, str], request.param)
    imported_module = cast(object, import_module(f"services.{module_name}.app.main"))
    module = cast(ServiceAppModule, imported_module)
    app = module.app
    if module_name == "api_gateway":
        client_names = (
            "auth_http_client",
            "catalog_http_client",
            "search_http_client",
            "user_http_client",
            "booking_http_client",
            "payment_http_client",
        )
        for client_name in client_names:
            setattr(app.state, client_name, ReadyOpenApiClient())
        def cleanup_gateway_clients() -> None:
            for client_name in client_names:
                delattr(app.state, client_name)

        request.addfinalizer(cleanup_gateway_clients)
    if module_name == "search_service":
        app.state.search_cache = ReadySearchCache()
        app.state.catalog_client = ReadyCatalogClient()
    if module_name == "user_service":
        app.state.search_service_client = ReadyUserSearchClient()
    if module_name in {"booking_service", "payment_service"}:
        engine = create_engine("sqlite://")
        monkeypatch.setattr(module, "get_engine", lambda: engine)
        app.state.auth_service_client = ReadyPaymentAuthClient()
        if module_name == "booking_service":
            app.state.catalog_client = ReadyCatalogClient()
            app.state.payment_client = ReadyPaymentAuthClient()
        request.addfinalizer(engine.dispose)
    return service_name, app


async def test_liveness_endpoint(service_app: tuple[str, FastAPI]) -> None:
    service_name, app = service_app
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "alive", "service": service_name}


async def test_readiness_endpoint(service_app: tuple[str, FastAPI]) -> None:
    service_name, app = service_app
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "service": service_name}


async def test_openapi_schema_is_available(
    service_app: tuple[str, FastAPI],
) -> None:
    service_name, app = service_app
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.get("/openapi.json")

    assert response.status_code == 200
    expected_title = "Travel App API" if service_name == "api-gateway" else service_name
    assert response.json()["info"]["title"] == expected_title
