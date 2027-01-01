"""Search orchestration, cache, API validation, and bundle tests."""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from datetime import date, timedelta
from decimal import Decimal
from typing import cast

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, MockTransport

from services.search_service.app.clients.catalog import CatalogClient, CatalogReader
from services.search_service.app.clients.groq_client import wrap_ai_package
from services.search_service.app.core.cache import JSONCache, make_cache_key
from services.search_service.app.core.config import settings as search_settings
from services.search_service.app.core.errors import (
    CatalogInvalidResponse,
    CatalogRejected,
    CatalogUnavailable,
)
from services.search_service.app.main import app
from services.search_service.app.schemas.search import (
    CombinedSearchParams,
    FlightRecommendationSet,
    FlightSearchParams,
    HolidayPackageResultSet,
    HolidaySearchParams,
    HotelRecommendationSet,
    HotelSearchParams,
    SuggestionsParams,
)
from services.search_service.app.services.combined_orchestrator import (
    CombinedSearchOrchestrator,
)
from services.search_service.app.services.flight_search import FlightSearchService
from services.search_service.app.services.holiday_search import HolidaySearchService
from services.search_service.app.services.hotel_search import HotelSearchService
from services.search_service.app.services.suggestions import SuggestionsService

FUTURE_DATE = date.today() + timedelta(days=60)
AIRPORT = {
    "code": "LHR",
    "name": "London Heathrow Demo Airport",
    "city": "London",
    "country": "United Kingdom",
    "timezone": "Europe/London",
}
DESTINATION_AIRPORT = {
    "code": "CDG",
    "name": "Paris North Demo Airport",
    "city": "Paris",
    "country": "France",
    "timezone": "Europe/Paris",
}


def _flight(
    number: str, price: int, destination: dict[str, str] | None = None
) -> dict[str, object]:
    return {
        "source_item_id": "00000000-0000-4000-8000-000000000001",
        "flight_number": number,
        "airline_code": "NA",
        "airline_name": "Northstar Air",
        "origin": AIRPORT,
        "destination": destination or DESTINATION_AIRPORT,
        "departure_time": "2027-06-01T08:00:00Z",
        "arrival_time": "2027-06-01T09:15:00Z",
        "duration_minutes": 75,
        "stops": 0,
        "cabin_class": "ECONOMY",
        "available_seats": 8,
        "price": price,
        "currency": "USD",
    }


def _hotel(
    name: str,
    latitude: float,
    longitude: float,
    *,
    city: str = "Paris",
    country: str = "France",
    star_rating: float = 4.0,
    guest_rating: float = 4.5,
    price: int = 120,
    amenities: list[str] | None = None,
) -> dict[str, object]:
    return {
        "source_item_id": "00000000-0000-4000-8000-000000000002",
        "name": name,
        "city": city,
        "country": country,
        "address": f"1 Fictional Street, {city}",
        "latitude": latitude,
        "longitude": longitude,
        "star_rating": star_rating,
        "guest_rating": guest_rating,
        "description": "A fictional test hotel.",
        "amenities": amenities or ["wifi", "breakfast"],
        "lowest_nightly_price": price,
        "currency": "EUR",
    }


class FakeCatalog:
    """In-memory Catalog HTTP contract substitute for isolated tests."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, object], str]] = []
        self.ready: bool = True
        self.flights: list[dict[str, object]] = [
            _flight("NA210", 520),
            _flight("NA211", 610),
        ]
        self.hotels: list[dict[str, object]] = [
            _hotel("Hotel A", 0.0, 0.0),
            _hotel("Hotel B", 0.0, 2.0),
            _hotel("Hotel C", 0.0, 20.0),
            _hotel(
                "London Harbor Hotel",
                51.5,
                -0.1,
                city="London",
                country="United Kingdom",
            ),
        ]
        self.holiday_error: Exception | None = None
        self.holiday_payload: dict[str, object] | None = None
        self.holidays: list[dict[str, object]] = [
            {
                "source_item_id": "00000000-0000-4000-8000-000000000003",
                "name": "Paris Cultural Escape",
                "destination": "Paris",
                "description": "A fictional package.",
                "duration_days": 5,
                "price": 800,
                "currency": "EUR",
                "rating": 4.7,
                "package_type": "CULTURAL",
                "included_items": ["Accommodation"],
                "available_from": "2026-01-01",
                "available_until": "2035-12-31",
            }
        ]

    async def get_json(
        self,
        path: str,
        params: Mapping[str, object] | None,
        correlation_id: str,
    ) -> dict[str, object]:
        values = dict(params or {})
        self.calls.append((path, values, correlation_id))
        if path == "/api/v1/flights/search":
            items = list(self.flights)
            origin = values.get("origin")
            destination = values.get("destination")
            if origin:
                items = [
                    item
                    for item in items
                    if cast(dict[str, object], item["origin"])["code"] == origin
                ]
            if destination:
                items = [
                    item
                    for item in items
                    if cast(dict[str, object], item["destination"])["code"]
                    == destination
                ]
            travellers = values.get("travellers", 1)
            items = [
                item
                for item in items
                if cast(int, item["available_seats"])
                >= int(cast(str | int, travellers))
            ]
            items.sort(key=lambda item: (item["price"], item["flight_number"]))
            return _page(items, values)
        if path == "/api/v1/hotels/search":
            return _page(self._filter_hotels(values), values)
        if path == "/api/v1/holidays/search":
            if self.holiday_error is not None:
                raise self.holiday_error
            if self.holiday_payload is not None:
                return self.holiday_payload
            items = list(self.holidays)
            destination = values.get("destination")
            if destination:
                items = [
                    item
                    for item in items
                    if str(destination).casefold()
                    in str(item["destination"]).casefold()
                ]
            minimum_rating = values.get("min_rating")
            if minimum_rating is not None:
                items = [
                    item
                    for item in items
                    if float(str(item["rating"])) >= float(str(minimum_rating))
                ]
            items.sort(key=lambda item: (item["price"], item["name"]))
            return _page(items, values)
        if path.startswith("/api/v1/airports/"):
            code = path.rsplit("/", maxsplit=1)[-1]
            airports = {
                "LHR": {
                    "code": "LHR",
                    "name": "London Heathrow Demo Airport",
                    "city": "London",
                    "country": "United Kingdom",
                    "timezone": "Europe/London",
                },
                "JFK": {
                    "code": "JFK",
                    "name": "New York Atlantic Demo Airport",
                    "city": "New York",
                    "country": "United States",
                    "timezone": "America/New_York",
                },
            }
            if code in airports:
                return cast(dict[str, object], airports[code])
            raise CatalogRejected()
        if path == "/api/v1/airports":
            return _page(
                [
                    {
                        "code": "CDG",
                        "name": "Paris North Demo Airport",
                        "city": "Paris",
                        "country": "France",
                        "timezone": "Europe/Paris",
                    }
                ],
                values,
            )
        if path == "/health/ready":
            return {"status": "ready", "service": "catalog-service"}
        raise AssertionError(f"Unexpected Catalog path: {path}")

    async def get_all_pages(
        self,
        path: str,
        params: Mapping[str, object],
        correlation_id: str,
    ) -> tuple[list[dict[str, object]], int]:
        values = dict(params)
        self.calls.append((path, values, correlation_id))
        items = self._filter_hotels(values)
        return items, len(items)

    async def check_ready(self, correlation_id: str) -> bool:
        self.calls.append(("/health/ready", {}, correlation_id))
        return self.ready

    def _filter_hotels(self, values: Mapping[str, object]) -> list[dict[str, object]]:
        items = list(self.hotels)
        destination = values.get("destination")
        if destination:
            items = [
                item
                for item in items
                if str(destination).casefold() in str(item["city"]).casefold()
                or str(destination).casefold() in str(item["country"]).casefold()
            ]
        minimum_stars = values.get("min_stars")
        if minimum_stars is not None:
            items = [
                item
                for item in items
                if float(cast(str | float, item["star_rating"]))
                >= float(str(minimum_stars))
            ]
        minimum_guest_rating = values.get("min_guest_rating")
        if minimum_guest_rating is not None:
            items = [
                item
                for item in items
                if float(cast(str | float, item["guest_rating"]))
                >= float(str(minimum_guest_rating))
            ]
        requested_amenities = values.get("amenity", [])
        if isinstance(requested_amenities, list):
            requested: set[str] = set()
            for amenity in cast(list[object], requested_amenities):
                if isinstance(amenity, str):
                    requested.add(amenity)
            items = [
                item
                for item in items
                if set(cast(list[str], item["amenities"])) >= requested
            ]
        if values.get("refundable") is True:
            return items
        return items


class FakeGroq:
    """In-memory Groq substitute with deterministic failure and call tracking."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        today = date.today()
        self.result = HolidayPackageResultSet.model_validate(
            {
                "packages": [
                    wrap_ai_package(
                        {
                            "name": f"Spring gardens idea {index}",
                            "destination": "Kyoto",
                            "description": "Explore temples and gardens in bloom.",
                            "duration_days": 6,
                            "price": 1850 + index * 100,
                            "currency": "GBP",
                            "rating": 4.5,
                            "package_type": "Cultural",
                            "included_items": [
                                "Temple walks",
                                "Garden visits",
                                "Breakfast",
                            ],
                            "available_from": (today + timedelta(days=30)).isoformat(),
                            "available_to": (today + timedelta(days=350)).isoformat(),
                            "start_date": (
                                today + timedelta(days=60 + index)
                            ).isoformat(),
                            "end_date": (
                                today + timedelta(days=66 + index)
                            ).isoformat(),
                        }
                    )
                    for index in range(1, 6)
                ]
            }
        )
        self.flight_calls: list[str] = []
        self.flight_result = FlightRecommendationSet.model_validate(
            {
                "recommendations": [
                    {
                        "departure_hour_utc": 7 + index,
                        "duration_minutes": 420 + index * 10,
                        "stops": index % 2,
                        "estimated_price_gbp": 500 + index * 100,
                    }
                    for index in range(5)
                ]
            }
        )
        self.hotel_calls: list[str] = []
        self.hotel_result = HotelRecommendationSet.model_validate(
            {
                "recommendations": [
                    {
                        "name": f"Illustrative stay concept {index}",
                        "description": "A fictional stay idea near the destination.",
                        "highlights": ["Walkable location", "Breakfast idea"],
                        "estimated_nightly_price_gbp": 150 + index * 25,
                    }
                    for index in range(1, 6)
                ]
            }
        )
        self.error: Exception | None = None

    async def generate(self, prompt: str) -> HolidayPackageResultSet:
        self.calls.append(prompt)
        if self.error is not None:
            raise self.error
        return self.result

    async def generate_flights(self, prompt: str) -> FlightRecommendationSet:
        self.flight_calls.append(prompt)
        if self.error is not None:
            raise self.error
        return self.flight_result

    async def generate_hotels(self, prompt: str) -> HotelRecommendationSet:
        self.hotel_calls.append(prompt)
        if self.error is not None:
            raise self.error
        return self.hotel_result


class FakeCache:
    """A test cache that records values, read counts, and expiration values."""

    def __init__(self) -> None:
        self.values: dict[str, object] = {}
        self.ready: bool = True
        self.reads: int = 0
        self.writes: list[tuple[str, int]] = []

    async def get(self, key: str) -> object | None:
        self.reads += 1
        return self.values.get(key)

    async def set(self, key: str, value: object, ttl_seconds: int) -> None:
        self.values[key] = value
        self.writes.append((key, ttl_seconds))

    async def ping(self) -> bool:
        return self.ready


def _page(
    items: list[dict[str, object]], values: Mapping[str, object]
) -> dict[str, object]:
    page = int(cast(str | int, values.get("page", 1)))
    page_size = int(cast(str | int, values.get("page_size", 20)))
    total = len(items)
    start = (page - 1) * page_size
    return {
        "items": items[start : start + page_size],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


@pytest.fixture
async def search_app() -> AsyncIterator[FastAPI]:
    catalog = FakeCatalog()
    cache = FakeCache()
    app.state.catalog_client = cast(CatalogReader, catalog)
    app.state.search_cache = cast(JSONCache, cache)
    app.state.groq_client = None
    app.state.test_catalog = catalog
    app.state.test_cache = cache
    yield app
    for attribute in (
        "catalog_client",
        "search_cache",
        "groq_client",
        "test_catalog",
        "test_cache",
    ):
        if hasattr(app.state, attribute):
            delattr(app.state, attribute)


async def _get(
    app_under_test: FastAPI, path: str, headers: dict[str, str] | None = None
) -> tuple[int, dict[str, object], dict[str, str]]:
    async with AsyncClient(
        transport=ASGITransport(app=app_under_test), base_url="http://testserver"
    ) as client:
        response = await client.get(path, headers=headers)
    return (
        response.status_code,
        cast(dict[str, object], response.json()),
        dict(response.headers),
    )


def test_cache_key_is_stable_for_parameter_order() -> None:
    first = make_cache_key("flights", {"destination": "JFK", "origin": "LHR"})
    second = make_cache_key("flights", {"origin": "LHR", "destination": "JFK"})

    assert first == second
    assert first.startswith("search:v1:flights:")


def test_groq_cache_key_varies_by_destination_month_travellers_and_criteria() -> None:
    service = HolidaySearchService(
        cast(CatalogReader, FakeCatalog()), FakeCache(), 900, groq_enabled=True
    )
    base = HolidaySearchParams(
        destination="Kyoto", start_date=FUTURE_DATE, travellers=1, flexible=True
    )
    variants = [
        base,
        base.model_copy(update={"destination": "Osaka"}),
        base.model_copy(update={"start_date": FUTURE_DATE + timedelta(days=40)}),
        base.model_copy(update={"travellers": 2}),
        base.model_copy(update={"season_tag": "spring"}),
    ]

    keys = [service._cache_key(params) for params in variants]

    assert len(set(keys)) == len(variants)
    assert keys[0].startswith("groq:holidays:v2:kyoto:")


@pytest.mark.asyncio
async def test_catalog_client_retries_and_propagates_correlation() -> None:
    attempts = 0
    correlation_id = "95db26aa-f731-4e77-bcc4-f076b97da4fd"

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ConnectError("temporary connection error", request=request)
        assert request.headers["x-correlation-id"] == correlation_id
        assert request.url.params.get_list("check") == ["one", "two"]
        return httpx.Response(200, json={"status": "ready"})

    http_client = AsyncClient(transport=MockTransport(handler))
    catalog = CatalogClient("http://catalog.test", http_client)
    try:
        payload = await catalog.get_json(
            "/health/ready", {"check": ["one", "two"]}, correlation_id
        )
    finally:
        await http_client.aclose()

    assert attempts == 2
    assert payload["status"] == "ready"


@pytest.mark.asyncio
async def test_flight_cache_hit_bypass_and_five_minute_ttl() -> None:
    catalog = FakeCatalog()
    cache = FakeCache()
    service = FlightSearchService(cast(CatalogReader, catalog), cache, 300)
    params = FlightSearchParams(
        origin="lhr", destination="cdg", departure_date=FUTURE_DATE
    )

    first = await service.search(params, "correlation-1")
    second = await service.search(params, "correlation-1")
    bypassed = await service.search(params, "correlation-1", nocache=True)

    assert first.total == second.total == bypassed.total == 2
    assert str(first.items[0].source_item_id) == "00000000-0000-4000-8000-000000000001"
    assert len(catalog.calls) == 2
    assert cache.writes[0][1] == 300


@pytest.mark.asyncio
async def test_empty_flight_search_returns_cached_ai_ideas() -> None:
    catalog = FakeCatalog()
    cache = FakeCache()
    groq = FakeGroq()
    service = FlightSearchService(
        cast(CatalogReader, catalog),
        cache,
        300,
        groq,
        ai_enabled=True,
        ai_cache_ttl_seconds=86_400,
    )
    params = FlightSearchParams(
        origin="LHR",
        destination="JFK",
        departure_date=FUTURE_DATE,
        return_date=FUTURE_DATE + timedelta(days=9),
    )

    first = await service.search(params, "correlation-ai-flight")
    larger_page = await service.search(
        params.model_copy(update={"page_size": 10}), "correlation-ai-flight"
    )

    assert first.total == larger_page.total == 4
    assert all(
        item.is_ai_generated and not item.indicative_price for item in first.items
    )
    assert all(
        item.is_bookable and item.source == "ai_generated" for item in first.items
    )
    assert all(
        isinstance(item.source_item_id, str)
        and item.source_item_id.startswith("ai_")
        for item in first.items
    )
    assert all(item.item_snapshot["is_demo"] is True for item in first.items)
    assert all(item.item_snapshot["type"] == "FLIGHT" for item in first.items)
    assert first.items[0].origin.city == "London"
    assert first.items[0].destination.city == "New York"
    assert first.items[0].departure_time.date() == FUTURE_DATE
    assert first.items[0].currency == "GBP"
    assert first.items[0].available_seats == 0
    assert len(groq.flight_calls) == 1
    assert any(key.startswith("groq:flights:") for key, _ttl in cache.writes)
    assert any(ttl == 86_400 for _key, ttl in cache.writes)
    assert any(ttl == 300 for _key, ttl in cache.writes)


@pytest.mark.asyncio
async def test_hotel_filters_are_mapped_and_distance_sort_paginates_stably() -> None:
    catalog = FakeCatalog()
    cache = FakeCache()
    service = HotelSearchService(cast(CatalogReader, catalog), cache, 300)
    params = HotelSearchParams(
        destination="Paris",
        check_in=FUTURE_DATE,
        check_out=FUTURE_DATE + timedelta(days=2),
        min_star_rating=Decimal("4.0"),
        guest_rating_min=Decimal("4.0"),
        amenities=["wifi", "breakfast"],
        sort="distance",
        page=2,
        page_size=1,
    )

    result = await service.search(params, "correlation-2")

    assert result.total == 3
    assert result.pages == 3
    assert result.items[0].name == "Hotel A"
    assert str(result.items[0].source_item_id) == "00000000-0000-4000-8000-000000000002"
    assert result.items[0].distance_km is not None
    path, catalog_params, correlation_id = catalog.calls[0]
    assert path == "/api/v1/hotels/search"
    assert catalog_params["min_stars"] == "4.0"
    assert catalog_params["min_guest_rating"] == "4.0"
    assert catalog_params["amenity"] == ["breakfast", "wifi"]
    assert correlation_id == "correlation-2"


@pytest.mark.asyncio
async def test_empty_hotel_search_returns_cached_bookable_demo_stays() -> None:
    catalog = FakeCatalog()
    catalog.hotels = []
    cache = FakeCache()
    groq = FakeGroq()
    service = HotelSearchService(
        cast(CatalogReader, catalog),
        cache,
        300,
        groq,
        ai_enabled=True,
        ai_cache_ttl_seconds=86_400,
    )
    params = HotelSearchParams(
        destination="Kyoto",
        check_in=FUTURE_DATE,
        check_out=FUTURE_DATE + timedelta(days=4),
    )

    result = await service.search(params, "correlation-ai-hotel")

    assert result.total == 4
    assert all(
        item.is_ai_generated and not item.indicative_price for item in result.items
    )
    assert all(
        item.is_bookable and item.source == "ai_generated" for item in result.items
    )
    assert all(
        isinstance(item.source_item_id, str) and item.source_item_id.startswith("ai_")
        for item in result.items
    )
    assert all(item.item_snapshot["is_demo"] is True for item in result.items)
    assert all(item.item_snapshot["type"] == "HOTEL" for item in result.items)
    assert all(
        item.item_snapshot["check_in"] == FUTURE_DATE.isoformat()
        for item in result.items
    )
    assert all(
        item.item_snapshot["check_out"]
        == (FUTURE_DATE + timedelta(days=4)).isoformat()
        for item in result.items
    )
    assert all(item.city == "Kyoto" and item.country is None for item in result.items)
    assert all(
        item.latitude is None and item.guest_rating is None for item in result.items
    )
    assert result.items[0].currency == "GBP"
    assert len(groq.hotel_calls) == 1
    assert any(key.startswith("groq:hotels:") for key, _ttl in cache.writes)
    assert any(ttl == 86_400 for _key, ttl in cache.writes)


@pytest.mark.asyncio
async def test_short_hotel_catalog_page_is_filled_with_bookable_demo_stays() -> None:
    catalog = FakeCatalog()
    catalog.hotels = catalog.hotels[:2]
    groq = FakeGroq()
    service = HotelSearchService(
        cast(CatalogReader, catalog),
        FakeCache(),
        300,
        groq,
        ai_enabled=True,
        max_results_before_fallback=4,
    )
    params = HotelSearchParams(
        destination="Paris",
        check_in=FUTURE_DATE,
        check_out=FUTURE_DATE + timedelta(days=4),
        page_size=10,
    )

    result = await service.search(params, "correlation-short-hotel-page")

    assert result.total == 4
    assert len(result.items) == 4
    assert sum(item.is_ai_generated for item in result.items) == 2
    assert all(item.is_bookable for item in result.items)
    assert len(groq.hotel_calls) == 1


@pytest.mark.asyncio
async def test_holiday_search_maps_rating_and_uses_fifteen_minute_ttl() -> None:
    catalog = FakeCatalog()
    cache = FakeCache()
    service = HolidaySearchService(cast(CatalogReader, catalog), cache, 900)
    params = HolidaySearchParams(
        destination="Paris",
        start_date=FUTURE_DATE,
        rating_min=Decimal("4.0"),
        flexible=True,
        season_tag="summer",
    )

    result = await service.search(params, "correlation-3")

    assert result.total == 1
    assert str(result.items[0].source_item_id) == "00000000-0000-4000-8000-000000000003"
    assert result.source == "catalog"
    assert result.recommendations == []
    assert catalog.calls[0][1]["min_rating"] == "4.0"
    assert catalog.calls[0][1]["flexible"] is True
    assert catalog.calls[0][1]["season_tag"] == "summer"
    assert cache.writes == []


@pytest.mark.asyncio
async def test_missing_groq_api_key_gracefully_serves_catalog_only(
    search_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_settings, "groq_fallback_enabled", True)
    monkeypatch.setattr(search_settings, "groq_api_key", None)

    status, body, _headers = await _get(
        search_app, "/api/v1/search/holidays?destination=Paris"
    )

    assert status == 200
    assert body["source"] == "catalog"
    items = cast(list[dict[str, object]], body["items"])
    assert len(items) == 1
    assert items[0]["is_ai_generated"] is False
    assert search_app.state.groq_client is None


@pytest.mark.asyncio
async def test_holiday_catalog_wins_and_is_called_for_every_request() -> None:
    catalog = FakeCatalog()
    catalog.holidays = [
        {**catalog.holidays[0], "name": f"Paris Package {index}"} for index in range(4)
    ]
    groq = FakeGroq()
    cache = FakeCache()
    service = HolidaySearchService(
        cast(CatalogReader, catalog),
        cache,
        900,
        groq,
        groq_enabled=True,
    )
    params = HolidaySearchParams(destination="Paris")

    first = await service.search(params, "correlation-catalog")
    second = await service.search(params, "correlation-catalog")

    assert first.source == second.source == "catalog"
    assert len(first.items) == 4
    assert all(not item.is_ai_generated for item in first.items)
    assert first.recommendations == second.recommendations == []
    assert len(catalog.calls) == 2
    assert cache.reads == 0
    assert groq.calls == []


@pytest.mark.asyncio
async def test_broad_holiday_search_returns_catalog_and_bookable_ai_packages() -> None:
    catalog = FakeCatalog()
    catalog.holidays = [
        {**catalog.holidays[0], "name": f"Catalog Package {index}"}
        for index in range(1, 5)
    ]
    cache = FakeCache()
    groq = FakeGroq()
    service = HolidaySearchService(
        cast(CatalogReader, catalog),
        cache,
        900,
        groq,
        groq_enabled=True,
    )

    result = await service.search(
        HolidaySearchParams(flexible=True), "correlation-broad-search"
    )

    assert result.source == "mixed"
    assert result.total == 8
    assert [item.name for item in result.items[:4]] == [
        "Catalog Package 1",
        "Catalog Package 2",
        "Catalog Package 3",
        "Catalog Package 4",
    ]
    assert [item.is_ai_generated for item in result.items] == [
        False, False, False, False, True, True, True, True
    ]
    assert all(item.is_bookable for item in result.items)
    assert all(item.source == "ai_generated" for item in result.items[4:])
    assert all(item.item_snapshot["is_demo"] is True for item in result.items[4:])
    assert result.recommendations == []
    assert len(groq.calls) == 1


@pytest.mark.asyncio
async def test_empty_catalog_uses_ai_cache_and_still_calls_catalog_first() -> None:
    catalog = FakeCatalog()
    catalog.holidays = []
    cache = FakeCache()
    groq = FakeGroq()
    service = HolidaySearchService(
        cast(CatalogReader, catalog),
        cache,
        900,
        groq,
        groq_enabled=True,
        groq_cache_ttl_seconds=123,
    )
    params = HolidaySearchParams(destination="Kyoto", flexible=True)

    first = await service.search(params, "correlation-ai")
    second = await service.search(params, "correlation-ai")

    assert first.source == second.source == "groq"
    assert len(first.items) == len(second.items) == 4
    assert first.total == second.total == 4
    assert all(item.is_ai_generated for item in first.items)
    assert first.items[0].destination == "Kyoto"
    assert first.items[0].currency == "GBP"
    assert first.items[0].indicative_price is False
    assert first.items[0].is_bookable is True
    assert first.items[0].source == "ai_generated"
    assert first.items[0].item_snapshot["is_demo"] is True
    assert first.recommendations == second.recommendations == []
    assert len(catalog.calls) == 2
    assert len(groq.calls) == 1
    assert "suggestion_count" in groq.calls[0]
    assert cache.writes[0][0].startswith("groq:holidays:v2:kyoto:any:1:")
    assert cache.writes[0][1] == 123
    assert "api_key" not in groq.calls[0]


@pytest.mark.asyncio
async def test_short_catalog_page_is_merged_before_bookable_ai_packages() -> None:
    catalog = FakeCatalog()
    catalog.holidays = [
        {**catalog.holidays[0], "name": f"Paris Package {index}"} for index in range(2)
    ]
    cache = FakeCache()
    groq = FakeGroq()
    service = HolidaySearchService(
        cast(CatalogReader, catalog),
        cache,
        900,
        groq,
        groq_enabled=True,
    )

    result = await service.search(
        HolidaySearchParams(destination="Paris", travellers=2),
        "correlation-mixed",
    )

    assert result.source == "mixed"
    assert result.total == 4
    assert len(result.items) == 4
    assert [item.is_ai_generated for item in result.items] == [False, False, True, True]
    assert all(item.currency == "GBP" for item in result.items[2:])
    assert all(item.is_bookable for item in result.items)
    assert all(item.source == "ai_generated" for item in result.items[2:])
    assert result.items[0].name == "Paris Package 0"
    assert result.items[0].currency == "EUR"
    assert cache.writes[0][0].startswith("groq:holidays:v2:paris:any:2:")


@pytest.mark.asyncio
async def test_groq_refresh_bypasses_cache_and_writes_fresh_result() -> None:
    catalog = FakeCatalog()
    catalog.holidays = []
    cache = FakeCache()
    groq = FakeGroq()
    service = HolidaySearchService(
        cast(CatalogReader, catalog), cache, 900, groq, groq_enabled=True
    )
    params = HolidaySearchParams(destination="Kyoto", start_date=FUTURE_DATE)

    _ = await service.search(params, "correlation-refresh")
    refreshed = await service.search(params, "correlation-refresh", groq_refresh=True)

    assert refreshed.total == 4
    assert len(groq.calls) == 2
    assert len(cache.writes) == 2
    assert cache.reads == 1
    assert ":" + FUTURE_DATE.strftime("%Y-%m") + ":1:" in cache.writes[0][0]


@pytest.mark.asyncio
async def test_disabled_or_failed_groq_returns_catalog_without_crashing() -> None:
    catalog = FakeCatalog()
    disabled_groq = FakeGroq()
    disabled = HolidaySearchService(
        cast(CatalogReader, catalog), FakeCache(), 900, disabled_groq
    )

    disabled_result = await disabled.search(
        HolidaySearchParams(), "correlation-disabled"
    )

    failed_groq = FakeGroq()
    failed_groq.error = RuntimeError("private provider detail")
    enabled = HolidaySearchService(
        cast(CatalogReader, catalog),
        FakeCache(),
        900,
        failed_groq,
        groq_enabled=True,
    )
    failed_result = await enabled.search(HolidaySearchParams(), "correlation-failed")

    assert disabled_result.source == failed_result.source == "catalog"
    assert len(disabled_result.items) == len(failed_result.items) == 1
    assert all(not item.is_ai_generated for item in disabled_result.items)
    assert all(not item.is_ai_generated for item in failed_result.items)
    assert disabled_groq.calls == []
    assert len(failed_groq.calls) == 1


@pytest.mark.asyncio
async def test_catalog_outage_uses_groq_or_reraises_safe_dependency_error() -> None:
    catalog = FakeCatalog()
    catalog.holiday_error = CatalogUnavailable()
    groq = FakeGroq()
    service = HolidaySearchService(
        cast(CatalogReader, catalog), FakeCache(), 900, groq, groq_enabled=True
    )

    result = await service.search(HolidaySearchParams(), "correlation-outage")

    assert result.source == "groq"
    assert result.items
    assert all(item.is_ai_generated for item in result.items)
    assert result.page == 1
    assert result.page_size == 20

    groq.error = RuntimeError("provider failure")
    with pytest.raises(CatalogUnavailable):
        await service.search(
            HolidaySearchParams(), "correlation-outage", groq_refresh=True
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("catalog_error", [CatalogRejected(), CatalogInvalidResponse()])
async def test_rejected_or_invalid_catalog_does_not_fallback(
    catalog_error: Exception,
) -> None:
    catalog = FakeCatalog()
    catalog.holiday_error = catalog_error
    groq = FakeGroq()
    service = HolidaySearchService(
        cast(CatalogReader, catalog), FakeCache(), 900, groq, groq_enabled=True
    )

    with pytest.raises(CatalogUnavailable):
        await service.search(HolidaySearchParams(), "correlation-invalid")

    assert groq.calls == []


@pytest.mark.asyncio
async def test_malformed_catalog_page_does_not_fallback() -> None:
    catalog = FakeCatalog()
    catalog.holiday_payload = {"items": "not-a-list", "page": 1}
    groq = FakeGroq()
    service = HolidaySearchService(
        cast(CatalogReader, catalog), FakeCache(), 900, groq, groq_enabled=True
    )

    with pytest.raises(CatalogInvalidResponse):
        await service.search(HolidaySearchParams(), "correlation-malformed")

    assert groq.calls == []


@pytest.mark.asyncio
async def test_combined_search_matches_destinations_without_caching() -> None:
    catalog = FakeCatalog()
    catalog.flights = [
        {**flight, "currency": "EUR"} for flight in catalog.flights
    ]
    cache = FakeCache()
    service = CombinedSearchOrchestrator(cast(CatalogReader, catalog), cache, 300, 300)
    params = CombinedSearchParams(
        origin="LHR",
        destination="CDG",
        departure_date=FUTURE_DATE,
        return_date=FUTURE_DATE + timedelta(days=3),
        travellers=2,
        rooms=1,
    )

    result = await service.search(params, "correlation-4")

    assert len(result.flights) == 2
    assert len(result.hotels) == 3
    assert len(result.bundles) == 6
    assert all(hotel.city == "Paris" for hotel in result.hotels)
    assert all(
        bundle.hotel.city == bundle.flight.destination.city for bundle in result.bundles
    )
    assert cache.reads == 0
    assert cache.writes == []


@pytest.mark.asyncio
async def test_combined_search_uses_ai_flights_and_matching_currency_hotels() -> None:
    catalog = FakeCatalog()
    catalog.flights = []
    catalog.hotels = []
    groq = FakeGroq()
    service = CombinedSearchOrchestrator(
        cast(CatalogReader, catalog),
        FakeCache(),
        300,
        300,
        groq,
        ai_enabled=True,
        max_results_before_fallback=4,
    )
    params = CombinedSearchParams(
        origin="LHR",
        destination="CDG",
        departure_date=FUTURE_DATE,
        return_date=FUTURE_DATE + timedelta(days=3),
        travellers=1,
        rooms=1,
    )

    result = await service.search(params, "correlation-ai-combined")

    assert result.flights
    assert all(flight.is_ai_generated for flight in result.flights)
    assert result.hotels
    assert all(hotel.is_ai_generated for hotel in result.hotels)
    assert result.bundles
    assert all(
        bundle.flight.currency == bundle.hotel.currency == "GBP"
        for bundle in result.bundles
    )
    assert len(groq.flight_calls) == 1
    assert len(groq.hotel_calls) == 1


@pytest.mark.asyncio
async def test_empty_flight_search_returns_empty_pagination() -> None:
    catalog = FakeCatalog()
    catalog.flights = []
    service = FlightSearchService(cast(CatalogReader, catalog), FakeCache(), 300)
    params = FlightSearchParams(
        origin="LHR", destination="CDG", departure_date=FUTURE_DATE
    )

    result = await service.search(params, "correlation-empty")

    assert result.items == []
    assert result.total == 0
    assert result.pages == 0


@pytest.mark.asyncio
async def test_suggestions_return_airports_and_destinations() -> None:
    catalog = FakeCatalog()
    result = await SuggestionsService(cast(CatalogReader, catalog)).search(
        SuggestionsParams(q="Par"),
        "correlation-5",
    )

    assert {item.type for item in result.items} == {"airport", "destination"}
    assert "CDG" in {item.value for item in result.items}
    assert "Paris" in {item.value for item in result.items}


@pytest.mark.asyncio
async def test_api_validation_uses_shared_error_envelope(search_app: FastAPI) -> None:
    status, body, headers = await _get(
        search_app,
        f"/api/v1/search/flights?origin=LHR&destination=LHR&departure_date={FUTURE_DATE.isoformat()}",
    )

    assert status == 422
    error = cast(dict[str, object], body["error"])
    assert error["code"] == "VALIDATION_ERROR"
    assert "origin and destination must differ" in str(error["details"])
    assert error["correlation_id"] == headers["x-correlation-id"]


@pytest.mark.asyncio
async def test_api_flight_search_propagates_correlation_and_returns_page(
    search_app: FastAPI,
) -> None:
    status, body, headers = await _get(
        search_app,
        f"/api/v1/search/flights?origin=LHR&destination=CDG&departure_date={FUTURE_DATE.isoformat()}&page_size=1",
        {"X-Correlation-ID": "95db26aa-f731-4e77-bcc4-f076b97da4fd"},
    )

    assert status == 200
    assert body["total"] == 2
    assert body["page_size"] == 1
    assert len(cast(list[object], body["items"])) == 1
    assert headers["x-correlation-id"] == "95db26aa-f731-4e77-bcc4-f076b97da4fd"


@pytest.mark.asyncio
async def test_api_unseeded_holiday_search_uses_ai_fallback(
    search_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_settings, "groq_fallback_enabled", True)
    monkeypatch.setattr(search_settings, "groq_api_key", "test-key")
    groq = FakeGroq()
    search_app.state.groq_client = groq

    status, body, _headers = await _get(
        search_app,
        "/api/v1/search/holidays?destination=Kyoto&flexible=true",
    )

    assert status == 200
    assert body["source"] == "groq"
    assert body["total"] == 4
    items = cast(list[dict[str, object]], body["items"])
    assert all(item["is_ai_generated"] is True for item in items)
    assert len(groq.calls) == 1


@pytest.mark.asyncio
async def test_api_broad_holiday_search_includes_ai_ideas_with_catalog(
    search_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_settings, "groq_fallback_enabled", True)
    monkeypatch.setattr(search_settings, "groq_api_key", "test-key")
    groq = FakeGroq()
    search_app.state.groq_client = groq

    status, body, _headers = await _get(
        search_app,
        "/api/v1/search/holidays?flexible=true",
    )

    assert status == 200
    assert body["source"] == "mixed"
    assert body["total"] == 5
    items = cast(list[dict[str, object]], body["items"])
    assert len(items) == 5
    assert items[0]["is_ai_generated"] is False
    assert all(item["is_bookable"] is True for item in items)
    assert all(item["is_ai_generated"] is True for item in items[1:])
    assert all(item["source"] == "ai_generated" for item in items[1:])
    assert body["recommendations"] == []
    assert len(groq.calls) == 1


@pytest.mark.asyncio
async def test_api_empty_lhr_jfk_search_returns_bookable_ai_demo_flights(
    search_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_settings, "groq_fallback_enabled", True)
    monkeypatch.setattr(search_settings, "groq_api_key", "test-key")
    search_app.state.groq_client = FakeGroq()
    departure = date.today() + timedelta(days=60)
    return_date = departure + timedelta(days=9)
    path = (
        "/api/v1/search/flights?origin=LHR&destination=JFK&departure_date="
        f"{departure.isoformat()}&return_date={return_date.isoformat()}"
        "&travellers=1&sort=departure&page_size=20&page=1"
    )

    status, body, _headers = await _get(search_app, path)

    assert status == 200
    assert body["total"] == 4
    items = cast(list[dict[str, object]], body["items"])
    assert all(item["is_ai_generated"] is True for item in items)
    assert all(item["indicative_price"] is False for item in items)
    assert all(item["is_bookable"] is True for item in items)
    assert all(item["source"] == "ai_generated" for item in items)
    assert all(str(item["source_item_id"]).startswith("ai_") for item in items)
    assert all(
        cast(dict[str, object], item["item_snapshot"])["is_demo"] is True
        for item in items
    )
    assert items[0]["currency"] == "GBP"


@pytest.mark.asyncio
async def test_api_empty_hotel_search_returns_bookable_ai_demo_stays(
    search_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_settings, "groq_fallback_enabled", True)
    monkeypatch.setattr(search_settings, "groq_api_key", "test-key")
    search_app.state.groq_client = FakeGroq()
    check_in = date.today() + timedelta(days=60)
    check_out = check_in + timedelta(days=4)
    path = (
        "/api/v1/search/hotels?destination=Kyoto&check_in="
        f"{check_in.isoformat()}&check_out={check_out.isoformat()}"
    )

    status, body, _headers = await _get(search_app, path)

    assert status == 200
    assert body["total"] == 4
    items = cast(list[dict[str, object]], body["items"])
    assert all(item["is_ai_generated"] is True for item in items)
    assert all(item["indicative_price"] is False for item in items)
    assert all(item["is_bookable"] is True for item in items)
    assert all(item["source"] == "ai_generated" for item in items)
    assert all(str(item["source_item_id"]).startswith("ai_") for item in items)
    assert all(
        cast(dict[str, object], item["item_snapshot"])["is_demo"] is True
        for item in items
    )
    assert all(item["guest_rating"] is None for item in items)


@pytest.mark.asyncio
async def test_api_combined_search_uses_configured_ai_fallbacks(
    search_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_settings, "groq_fallback_enabled", True)
    monkeypatch.setattr(search_settings, "groq_api_key", "test-key")
    catalog = cast(FakeCatalog, search_app.state.test_catalog)
    catalog.flights = []
    catalog.hotels = []
    groq = FakeGroq()
    search_app.state.groq_client = groq
    departure = date.today() + timedelta(days=60)
    checkout = departure + timedelta(days=4)
    path = (
        "/api/v1/search/combined?origin=LHR&destination=CDG&departure_date="
        f"{departure.isoformat()}&return_date={checkout.isoformat()}"
        "&travellers=1&rooms=1"
    )

    status, body, _headers = await _get(search_app, path)

    assert status == 200
    flights = cast(list[dict[str, object]], body["flights"])
    hotels = cast(list[dict[str, object]], body["hotels"])
    bundles = cast(list[dict[str, object]], body["bundles"])
    assert flights and all(item["is_ai_generated"] is True for item in flights)
    assert hotels and all(item["is_ai_generated"] is True for item in hotels)
    assert bundles
    assert all(
        cast(dict[str, object], bundle["flight"])["currency"]
        == cast(dict[str, object], bundle["hotel"])["currency"]
        == "GBP"
        for bundle in bundles
    )
    assert len(groq.flight_calls) == 1
    assert len(groq.hotel_calls) == 1
    assert cast(FakeCache, search_app.state.test_cache).writes == []


def test_distance_sort_breaks_equal_distances_by_name() -> None:
    hotels = [
        _hotel("Zeta", 48.0, 2.0),
        _hotel("Alpha", 48.0, 2.0),
    ]

    sorted_hotels = HotelSearchService.sort_by_distance(hotels)

    assert [hotel.name for hotel in sorted_hotels] == ["Alpha", "Zeta"]
    assert sorted_hotels[0].distance_km == sorted_hotels[1].distance_km


@pytest.mark.asyncio
async def test_api_rejects_invalid_ranges_and_page_bounds(search_app: FastAPI) -> None:
    check_in = (FUTURE_DATE + timedelta(days=4)).isoformat()
    check_out = (FUTURE_DATE + timedelta(days=3)).isoformat()
    path = (
        "/api/v1/search/hotels?destination=Paris&check_in="
        + check_in
        + "&check_out="
        + check_out
    )
    status, body, _headers = await _get(search_app, path)

    assert status == 422
    error = cast(dict[str, object], body["error"])
    assert error["code"] == "VALIDATION_ERROR"
    assert "check_out must be later than check_in" in str(error["details"])

    page_bounds_path = "/api/v1/search/flights?origin=LHR&destination=CDG"
    page_bounds_path += f"&departure_date={FUTURE_DATE.isoformat()}&page_size=101"
    status, body, _headers = await _get(search_app, page_bounds_path)

    assert status == 422
    assert cast(dict[str, object], body["error"])["code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_health_readiness_checks_catalog_and_redis(search_app: FastAPI) -> None:
    status, body, _headers = await _get(search_app, "/health/ready")

    assert status == 200
    assert body == {"status": "ready", "service": "search-service"}


@pytest.mark.asyncio
async def test_health_readiness_fails_when_redis_is_down(search_app: FastAPI) -> None:
    cache = cast(FakeCache, search_app.state.test_cache)
    cache.ready = False

    status, body, _headers = await _get(search_app, "/health/ready")

    assert status == 503
    error = cast(dict[str, object], body["error"])
    assert error["code"] == "DEPENDENCY_UNAVAILABLE"
    assert error["details"] == {"redis": False, "catalog": True}
