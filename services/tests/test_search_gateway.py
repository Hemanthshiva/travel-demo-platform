"""API Gateway proxy tests for the Search Service routes."""

import httpx
import pytest
from httpx import ASGITransport, AsyncClient, MockTransport

from services.api_gateway.app.main import (
    SEARCH_SERVICE_TIMEOUT_SECONDS,
    app,
    lifespan,
)


@pytest.mark.asyncio
async def test_search_upstream_timeout_allows_ai_fallback_retries() -> None:
    async with lifespan(app):
        timeout = app.state.search_http_client.timeout
        assert timeout.read == SEARCH_SERVICE_TIMEOUT_SECONDS

    for client_name in (
        "auth_http_client",
        "catalog_http_client",
        "search_http_client",
        "user_http_client",
        "payment_http_client",
        "booking_http_client",
    ):
        delattr(app.state, client_name)


@pytest.mark.asyncio
async def test_gateway_forwards_search_query_and_correlation_id() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/search/flights"
        assert request.url.params["origin"] == "LHR"
        assert (
            request.headers["x-correlation-id"]
            == "95db26aa-f731-4e77-bcc4-f076b97da4fd"
        )
        return httpx.Response(200, json={"items": [], "total": 0})

    client = AsyncClient(transport=MockTransport(handler))
    app.state.search_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.get(
            "/api/v1/search/flights?origin=LHR",
            headers={"X-Correlation-ID": "95db26aa-f731-4e77-bcc4-f076b97da4fd"},
        )
    await client.aclose()
    del app.state.search_http_client

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0}
    assert (
        response.headers["x-correlation-id"] == "95db26aa-f731-4e77-bcc4-f076b97da4fd"
    )


@pytest.mark.asyncio
async def test_gateway_returns_safe_error_when_search_is_down() -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = AsyncClient(transport=MockTransport(handler))
    app.state.search_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.get("/api/v1/search/suggestions?q=Par")
    await client.aclose()
    del app.state.search_http_client

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert (
        response.json()["error"]["correlation_id"]
        == response.headers["x-correlation-id"]
    )


@pytest.mark.asyncio
async def test_gateway_forwards_user_authorization_and_request_body() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "PATCH"
        assert request.url.path == "/api/v1/user/profile"
        assert request.headers["authorization"] == "Bearer user-access-token"
        assert request.headers["x-correlation-id"]
        assert request.read() == b'{"preferred_currency":"EUR"}'
        return httpx.Response(200, json={"preferred_currency": "EUR"})

    client = AsyncClient(transport=MockTransport(handler))
    app.state.user_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.patch(
            "/api/v1/user/profile",
            headers={"Authorization": "Bearer user-access-token"},
            json={"preferred_currency": "EUR"},
        )
    await client.aclose()
    del app.state.user_http_client

    assert response.status_code == 200
    assert response.json() == {"preferred_currency": "EUR"}


@pytest.mark.asyncio
async def test_gateway_forwards_payment_auth_idempotency_and_correlation() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/v1/payments/authorize"
        assert request.headers["authorization"] == "Bearer payment-access-token"
        assert request.headers["idempotency-key"] == "booking-payment-42"
        assert (
            request.headers["x-correlation-id"]
            == "95db26aa-f731-4e77-bcc4-f076b97da4fd"
        )
        assert request.read() == b'{"total_amount":"12.00"}'
        return httpx.Response(200, json={"status": "CAPTURED"})

    client = AsyncClient(transport=MockTransport(handler))
    app.state.payment_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.post(
            "/api/v1/payments/authorize",
            headers={
                "Authorization": "Bearer payment-access-token",
                "Idempotency-Key": "booking-payment-42",
                "X-Correlation-ID": "95db26aa-f731-4e77-bcc4-f076b97da4fd",
            },
            json={"total_amount": "12.00"},
        )
    await client.aclose()
    del app.state.payment_http_client

    assert response.status_code == 200
    assert response.json() == {"status": "CAPTURED"}
    assert (
        response.headers["x-correlation-id"] == "95db26aa-f731-4e77-bcc4-f076b97da4fd"
    )


@pytest.mark.asyncio
async def test_gateway_forwards_booking_identity_and_idempotency() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/v1/bookings"
        assert request.headers["authorization"] == "Bearer booking-access-token"
        assert request.headers["idempotency-key"] == "booking-create-42"
        assert (
            request.headers["x-correlation-id"]
            == "95db26aa-f731-4e77-bcc4-f076b97da4fd"
        )
        assert request.read() == b'{"quote_id":"quote-id"}'
        return httpx.Response(
            201,
            json={"booking_reference": "DEMO123456"},
            headers={"Idempotent-Replay": "false"},
        )

    client = AsyncClient(transport=MockTransport(handler))
    app.state.booking_http_client = client
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as test_client:
        response = await test_client.post(
            "/api/v1/bookings",
            headers={
                "Authorization": "Bearer booking-access-token",
                "Idempotency-Key": "booking-create-42",
                "X-Correlation-ID": "95db26aa-f731-4e77-bcc4-f076b97da4fd",
            },
            json={"quote_id": "quote-id"},
        )
    await client.aclose()
    del app.state.booking_http_client

    assert response.status_code == 201
    assert response.json() == {"booking_reference": "DEMO123456"}
    assert response.headers["idempotent-replay"] == "false"
