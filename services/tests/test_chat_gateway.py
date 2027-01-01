"""API Gateway proxy tests for the booking assistant endpoint."""

import httpx
import pytest
from httpx import ASGITransport, AsyncClient, MockTransport

from services.api_gateway.app.main import app


@pytest.mark.asyncio
async def test_gateway_forwards_chat_message_and_identity_headers() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.host == "booking-service"
        assert request.url.path == "/api/v1/chat"
        assert request.headers["authorization"] == "Bearer test-token"
        assert request.headers["content-type"] == "application/json"
        assert request.headers["x-correlation-id"] == (
            "95db26aa-f731-4e77-bcc4-f076b97da4fd"
        )
        assert request.read() == b'{"message":"my bookings"}'
        return httpx.Response(
            200,
            json={"reply": "Here are your bookings.", "bookings": []},
        )

    client = AsyncClient(transport=MockTransport(handler))
    app.state.booking_http_client = client
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
        ) as test_client:
            response = await test_client.post(
                "/api/v1/chat",
                headers={
                    "Authorization": "Bearer test-token",
                    "X-Correlation-ID": "95db26aa-f731-4e77-bcc4-f076b97da4fd",
                },
                json={"message": "my bookings"},
            )
    finally:
        await client.aclose()
        del app.state.booking_http_client

    assert response.status_code == 200
    assert response.json() == {"reply": "Here are your bookings.", "bookings": []}
