"""Groq SDK tests using mocked asynchronous HTTP responses."""

from __future__ import annotations

import json
from datetime import date, timedelta

import httpx
import pytest
from groq import AsyncGroq

from services.search_service.app.clients.groq_client import (
    GROQ_CHAT_COMPLETIONS_URL,
    MAX_GROQ_RESPONSE_BYTES,
    GroqClient,
)

GROQ_API_ROOT = GROQ_CHAT_COMPLETIONS_URL.split("/openai/v1/", maxsplit=1)[0]


def _sdk_client(
    transport: httpx.AsyncBaseTransport, *, max_retries: int = 0
) -> AsyncGroq:
    return AsyncGroq(
        api_key="test-secret",
        base_url=GROQ_API_ROOT,
        max_retries=max_retries,
        timeout=15.0,
        http_client=httpx.AsyncClient(transport=transport),
    )


def _success(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content}}]},
    )


def _recommendation(description: str = "A fictional itinerary idea.") -> str:
    today = date.today()
    start_date = today + timedelta(days=60)
    return json.dumps(
        {
            "packages": [
                {
                    "name": "Spring gardens",
                    "destination": "Kyoto",
                    "description": description,
                    "duration_days": 6,
                    "price": 1850,
                    "currency": "GBP",
                    "rating": 4.6,
                    "package_type": "Cultural",
                    "included_items": [
                        "Garden walks",
                        "Breakfast",
                        "Local transfers",
                    ],
                    "available_from": (today + timedelta(days=10)).isoformat(),
                    "available_to": (today + timedelta(days=300)).isoformat(),
                    "start_date": start_date.isoformat(),
                    "end_date": (start_date + timedelta(days=6)).isoformat(),
                }
            ]
        }
    )


@pytest.mark.asyncio
async def test_groq_sdk_requests_unconstrained_json_and_validates_output() -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == GROQ_CHAT_COMPLETIONS_URL
        assert request.headers["authorization"] == "Bearer test-secret"
        request_body = json.loads(request.content)
        assert request_body["model"] == "openai/gpt-oss-20b"
        assert "response_format" not in request_body
        assert "EXACT JSON schema" in request_body["messages"][0]["content"]
        assert "fictional/demo data only" in request_body["messages"][0]["content"]
        return _success(_recommendation())

    client = GroqClient(
        "test-secret",
        "openai/gpt-oss-20b",
        client=_sdk_client(httpx.MockTransport(handler)),
    )
    try:
        result = await client.generate('{"destination":"Kyoto"}')
    finally:
        await client.aclose()

    package = result.packages[0]
    assert isinstance(package.id, str) and package.id.startswith("ai_")
    assert package.source == "ai_generated"
    assert package.is_ai_generated is True
    assert package.is_bookable is True
    assert package.price == 1850
    assert package.item_snapshot["is_demo"] is True
    assert package.item_snapshot["id"] == package.id


@pytest.mark.asyncio
async def test_holiday_generation_normalizes_mismatched_dates_and_criteria() -> None:
    today = date.today()
    requested_start = today + timedelta(days=24)
    payload = json.loads(_recommendation())
    package_data = payload["packages"][0]
    package_data.update(
        {
            "destination": "Kyoto",
            "duration_days": 6,
            "currency": "USD",
            "available_from": "2026-01-01",
            "available_to": "2026-12-31",
            "start_date": "2026-10-31",
            "end_date": "2026-11-06",
            "itinerary": ["provider-only extra field"],
        }
    )
    content = f"```json\n{json.dumps(payload)}\n```"

    async def handler(request: httpx.Request) -> httpx.Response:
        request_body = json.loads(request.content)
        assert "response_format" not in request_body
        return _success(content)

    client = GroqClient(
        "test-secret",
        "openai/gpt-oss-20b",
        client=_sdk_client(httpx.MockTransport(handler)),
    )
    prompt = json.dumps(
        {
            "preferences": {
                "destination": "London",
                "start_date": requested_start.isoformat(),
                "duration_days": 3,
                "travellers": 1,
                "flexible": True,
            },
            "suggestion_count": 4,
            "currency": "GBP",
        }
    )
    try:
        result = await client.generate(prompt)
    finally:
        await client.aclose()

    package = result.packages[0]
    assert package.destination == "London"
    assert package.duration_days == 3
    assert package.currency == "GBP"
    assert package.start_date == requested_start
    assert package.end_date == requested_start + timedelta(days=3)
    assert package.available_from <= package.start_date
    assert package.available_to >= package.end_date
    assert package.available_from >= today
    assert package.available_to <= today + timedelta(days=366)
    assert package.item_snapshot["destination"] == "London"
    assert package.item_snapshot["currency"] == "GBP"


@pytest.mark.asyncio
async def test_groq_sdk_validates_illustrative_flight_recommendations() -> None:
    response_json = json.dumps(
        {
            "recommendations": [
                {
                    "departure_hour_utc": 8,
                    "duration_minutes": 430,
                    "stops": 1,
                    "estimated_price_gbp": 640,
                }
            ]
        }
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        request_body = json.loads(request.content)
        assert "not live fares" in request_body["messages"][0]["content"]
        return _success(response_json)

    client = GroqClient(
        "test-secret",
        "openai/gpt-oss-20b",
        client=_sdk_client(httpx.MockTransport(handler)),
    )
    try:
        result = await client.generate_flights('{"origin":"LHR","destination":"JFK"}')
    finally:
        await client.aclose()

    assert result.recommendations[0].departure_hour_utc == 8
    assert result.recommendations[0].estimated_price_gbp == 640


@pytest.mark.asyncio
async def test_groq_sdk_validates_fictional_hotel_concepts() -> None:
    response_json = json.dumps(
        {
            "recommendations": [
                {
                    "name": "Canal-side retreat concept",
                    "description": "A fictional, quiet base near the old town.",
                    "highlights": ["Walkable location", "Breakfast idea"],
                    "estimated_nightly_price_gbp": 180,
                }
            ]
        }
    )

    async def handler(request: httpx.Request) -> httpx.Response:
        request_body = json.loads(request.content)
        assert "Do not use real hotel brands" in request_body["messages"][0]["content"]
        return _success(response_json)

    client = GroqClient(
        "test-secret", "test-model", client=_sdk_client(httpx.MockTransport(handler))
    )
    try:
        result = await client.generate_hotels('{"destination":"Kyoto"}')
    finally:
        await client.aclose()

    assert result.recommendations[0].estimated_nightly_price_gbp == 180


@pytest.mark.asyncio
async def test_groq_sdk_retries_transient_failure_before_success() -> None:
    attempts = 0

    async def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, json={"error": "temporary"})
        return _success(_recommendation())

    client = GroqClient(
        "test-secret",
        "test-model",
        client=_sdk_client(httpx.MockTransport(handler), max_retries=2),
    )
    try:
        result = await client.generate("{}")
    finally:
        await client.aclose()

    assert attempts == 3
    assert len(result.packages) == 1


@pytest.mark.asyncio
async def test_groq_client_ignores_provider_supplied_booking_identity() -> None:
    payload = json.loads(_recommendation())
    item = payload["packages"][0]
    item["is_bookable"] = True
    item["id"] = "provider-controlled-id"

    async def handler(_request: httpx.Request) -> httpx.Response:
        return _success(json.dumps(payload))

    client = GroqClient(
        "test-secret", "test-model", client=_sdk_client(httpx.MockTransport(handler))
    )
    try:
        result = await client.generate("{}")
    finally:
        await client.aclose()

    assert result.packages[0].is_bookable is True
    assert isinstance(result.packages[0].id, str)
    assert result.packages[0].id.startswith("ai_")
    assert result.packages[0].id != "provider-controlled-id"


@pytest.mark.asyncio
async def test_groq_client_rejects_oversized_response() -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        return _success(_recommendation("x" * MAX_GROQ_RESPONSE_BYTES))

    client = GroqClient(
        "test-secret", "test-model", client=_sdk_client(httpx.MockTransport(handler))
    )
    try:
        with pytest.raises(ValueError, match="response exceeded the size limit"):
            await client.generate("{}")
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_groq_client_rejects_oversized_prompt_before_request() -> None:
    async def handler(_request: httpx.Request) -> httpx.Response:
        raise AssertionError("oversized prompts must not reach Groq")

    client = GroqClient(
        "test-secret", "test-model", client=_sdk_client(httpx.MockTransport(handler))
    )
    try:
        with pytest.raises(ValueError, match="prompt exceeded the size limit"):
            await client.generate("x" * 5_000)
    finally:
        await client.aclose()
