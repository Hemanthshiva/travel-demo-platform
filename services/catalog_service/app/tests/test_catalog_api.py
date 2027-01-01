"""Catalog HTTP API and deterministic seed integration tests."""

from collections.abc import Iterator
from datetime import date
from typing import cast
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.catalog_service.app.core.config import settings
from services.catalog_service.app.db.models import (
    Airline,
    Airport,
    Base,
    Flight,
    HolidayPackage,
    Hotel,
    Promotion,
    Room,
)
from services.catalog_service.app.db.seed import seed_catalog
from services.catalog_service.app.db.session import get_db
from services.catalog_service.app.main import app


@pytest.fixture
def seeded_catalog_app() -> Iterator[FastAPI]:
    """Use a seeded isolated in-memory database for each API test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session_factory = sessionmaker(
        bind=engine, autoflush=False, expire_on_commit=False
    )

    def override_get_db() -> Iterator[Session]:
        with test_session_factory() as session:
            yield session

    with test_session_factory() as session:
        seed_catalog(session)

    app.dependency_overrides[get_db] = override_get_db
    yield app
    app.dependency_overrides.clear()
    engine.dispose()


def _seeded_id(entity: str, key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"travel-catalog-seed:{entity}:{key}")


async def _get(
    app_under_test: FastAPI, path: str
) -> tuple[int, dict[str, object], dict[str, str]]:
    async with AsyncClient(
        transport=ASGITransport(app=app_under_test), base_url="http://testserver"
    ) as client:
        response = await client.get(path)
    body = cast(dict[str, object], response.json())
    return response.status_code, body, dict(response.headers)


@pytest.mark.asyncio
async def test_airport_search_filters_and_paginates(
    seeded_catalog_app: FastAPI,
) -> None:
    status, body, _headers = await _get(
        seeded_catalog_app, "/api/v1/airports?country=United%20Kingdom&page_size=1"
    )

    assert status == 200
    assert body["total"] == 2
    assert body["pages"] == 2
    items = cast(list[dict[str, object]], body["items"])
    assert items[0]["code"] == "LGW"


@pytest.mark.asyncio
async def test_airport_lookup_returns_safe_not_found_error(
    seeded_catalog_app: FastAPI,
) -> None:
    status, body, headers = await _get(seeded_catalog_app, "/api/v1/airports/XXX")

    assert status == 404
    error = cast(dict[str, object], body["error"])
    assert error["code"] == "NOT_FOUND"
    assert error["correlation_id"] == headers["x-correlation-id"]


@pytest.mark.asyncio
async def test_flight_search_applies_route_date_cabin_and_availability(
    seeded_catalog_app: FastAPI,
) -> None:
    status, body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/flights/search?origin=LHR&destination=JFK&departure_date=2027-06-01"
        "&travellers=2&cabin_class=ECONOMY&max_stops=0&sort=price",
    )

    assert status == 200
    assert body["total"] == 1
    item = cast(list[dict[str, object]], body["items"])[0]
    assert cast(str, item["flight_number"]).startswith("NA")
    assert item["cabin_class"] == "ECONOMY"
    assert item["departure_time"] == "2027-06-01T07:00:00Z"
    assert item["source_item_id"] == str(
        _seeded_id("flight", "NA:210:2027-06-01T07:00:00+00:00:ECONOMY")
    )


@pytest.mark.asyncio
async def test_flight_search_rejects_same_airport_route(
    seeded_catalog_app: FastAPI,
) -> None:
    status, body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/flights/search?origin=LHR&destination=LHR&departure_date=2027-06-01",
    )

    assert status == 422
    error = cast(dict[str, object], body["error"])
    assert error["code"] == "VALIDATION_ERROR"
    assert error["details"]


@pytest.mark.asyncio
async def test_hotel_search_filters_amenity_refundability_and_price(
    seeded_catalog_app: FastAPI,
) -> None:
    status, body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/hotels/search?destination=London&check_in=2027-06-01"
        "&check_out=2027-06-04&guests=2&amenity=wifi&refundable=true&sort=price",
    )

    assert status == 200
    assert cast(int, body["total"]) >= 1
    item = cast(list[dict[str, object]], body["items"])[0]
    assert item["city"] == "London"
    assert "wifi" in cast(list[str], item["amenities"])
    assert item["currency"] == "GBP"
    assert item["source_item_id"] == str(_seeded_id("room", "1:Standard King"))


@pytest.mark.asyncio
async def test_holiday_search_filters_destination_dates_and_rating(
    seeded_catalog_app: FastAPI,
) -> None:
    status, body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/holidays/search?destination=Paris&start_date=2027-06-01"
        "&min_rating=4.0&sort=rating",
    )

    assert status == 200
    assert cast(int, body["total"]) >= 1
    for item in cast(list[dict[str, object]], body["items"]):
        assert item["destination"] == "Paris"
        assert UUID(cast(str, item["source_item_id"]))
        assert float(cast(str | float, item["rating"])) >= 4.0


@pytest.mark.asyncio
async def test_search_result_selection_ids_resolve_to_catalog_booking_items(
    seeded_catalog_app: FastAPI,
) -> None:
    flight_status, flight_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/flights/search?origin=LHR&destination=JFK"
        "&departure_date=2027-06-01&cabin_class=ECONOMY",
    )
    hotel_status, hotel_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/hotels/search?destination=London&check_in=2027-06-01"
        "&check_out=2027-06-04",
    )
    holiday_status, holiday_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/holidays/search?destination=Paris&start_date=2027-06-01",
    )

    assert flight_status == hotel_status == holiday_status == 200
    flight = cast(list[dict[str, object]], flight_body["items"])[0]
    hotel = cast(list[dict[str, object]], hotel_body["items"])[0]
    holiday = cast(list[dict[str, object]], holiday_body["items"])[0]
    selections = (
        ("FLIGHT", cast(str, flight["source_item_id"]), "quantity=1"),
        (
            "HOTEL",
            cast(str, hotel["source_item_id"]),
            "quantity=1&start_date=2027-06-01&end_date=2027-06-04&guests=1",
        ),
        (
            "PACKAGE",
            cast(str, holiday["source_item_id"]),
            "quantity=1&start_date=2027-06-01&guests=1",
        ),
    )
    for item_type, item_id, query in selections:
        status, body, _headers = await _get(
            seeded_catalog_app,
            f"/api/v1/booking-items/{item_type}/{item_id}?{query}",
        )
        assert status == 200
        assert body["source_item_id"] == item_id


@pytest.mark.asyncio
async def test_inspired_demo_seed_results_are_bookable_catalog_inventory(
    seeded_catalog_app: FastAPI,
) -> None:
    flight_status, flight_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/flights/search?origin=LHR&destination=KYO"
        "&departure_date=2027-06-01&cabin_class=ECONOMY",
    )
    hotel_status, hotel_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/hotels/search?destination=Kyoto&check_in=2027-06-01"
        "&check_out=2027-06-04&guests=2",
    )
    lisbon_status, lisbon_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/hotels/search?destination=Lisbon&check_in=2027-06-01"
        "&check_out=2027-06-04&guests=2",
    )
    holiday_status, holiday_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/holidays/search?destination=Kyoto&start_date=2027-06-01",
    )

    assert flight_status == hotel_status == lisbon_status == holiday_status == 200
    flight = cast(list[dict[str, object]], flight_body["items"])[0]
    hotel = cast(list[dict[str, object]], hotel_body["items"])[0]
    lisbon_hotel = cast(list[dict[str, object]], lisbon_body["items"])[0]
    holiday = cast(list[dict[str, object]], holiday_body["items"])[0]
    for item in (flight, hotel, holiday):
        assert item["source_item_id"]
    assert lisbon_hotel["country"] == "Portugal"
    assert lisbon_hotel["source_item_id"]

    selections = (
        ("FLIGHT", cast(str, flight["source_item_id"]), "quantity=1"),
        (
            "HOTEL",
            cast(str, hotel["source_item_id"]),
            "quantity=1&start_date=2027-06-01&end_date=2027-06-04&guests=2",
        ),
        (
            "PACKAGE",
            cast(str, holiday["source_item_id"]),
            "quantity=1&start_date=2027-06-01&guests=1",
        ),
    )
    for item_type, item_id, query in selections:
        status, body, _headers = await _get(
            seeded_catalog_app,
            f"/api/v1/booking-items/{item_type}/{item_id}?{query}",
        )
        assert status == 200
        assert body["source_item_id"] == item_id


@pytest.mark.asyncio
async def test_flexible_holiday_search_ignores_dates_and_matches_season_tag(
    seeded_catalog_app: FastAPI,
) -> None:
    strict_status, strict_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/holidays/search?destination=Dubai&start_date=2028-07-15",
    )
    flexible_status, flexible_body, _headers = await _get(
        seeded_catalog_app,
        "/api/v1/holidays/search?destination=Dubai&start_date=2028-07-15"
        "&flexible=true&season_tag=summer",
    )

    assert strict_status == flexible_status == 200
    assert strict_body["total"] == 0
    assert cast(int, flexible_body["total"]) >= 1
    for item in cast(list[dict[str, object]], flexible_body["items"]):
        assert item["destination"] == "Dubai"
        assert item["flexible_dates"] is True
        assert "summer" in cast(str, item["season_tags"])


@pytest.mark.asyncio
async def test_featured_and_popular_holiday_collections_are_ordered(
    seeded_catalog_app: FastAPI,
) -> None:
    featured_status, featured_body, _headers = await _get(
        seeded_catalog_app, "/api/v1/holidays/featured?page_size=20"
    )
    popular_status, popular_body, _headers = await _get(
        seeded_catalog_app, "/api/v1/holidays/popular?page_size=3"
    )

    featured_items = cast(list[dict[str, object]], featured_body["items"])
    popular_items = cast(list[dict[str, object]], popular_body["items"])
    assert featured_status == popular_status == 200
    assert featured_body["total"] == 8
    assert all(item["is_featured"] is True for item in featured_items)
    assert [item["popularity_score"] for item in featured_items] == sorted(
        (cast(int, item["popularity_score"]) for item in featured_items), reverse=True
    )
    assert [item["popularity_score"] for item in popular_items] == [100, 97, 94]


@pytest.mark.asyncio
async def test_promotions_only_lists_active_valid_codes(
    seeded_catalog_app: FastAPI,
) -> None:
    status, body, _headers = await _get(seeded_catalog_app, "/api/v1/promotions")

    assert status == 200
    assert body["total"] == 8
    codes = {
        cast(str, item["code"]) for item in cast(list[dict[str, object]], body["items"])
    }
    assert "DEMO10" in codes
    assert "PAUSED10" not in codes
    assert "SOLDOUT" not in codes


@pytest.mark.asyncio
async def test_booking_quote_for_flight_uses_catalog_flight_id(
    seeded_catalog_app: FastAPI,
) -> None:
    flight_id = _seeded_id("flight", "NA:210:2027-06-01T07:00:00+00:00:ECONOMY")
    status, body, _headers = await _get(
        seeded_catalog_app,
        f"/api/v1/booking-items/FLIGHT/{flight_id}?quantity=2",
    )

    assert status == 200
    assert body["item_type"] == "FLIGHT"
    assert body["source_item_id"] == str(flight_id)
    assert body["start_date"] == "2027-06-01"
    assert body["end_date"] == "2027-06-01"
    assert body["unit_price"] == "520.00"
    assert body["total_price"] == "1040.00"
    assert cast(dict[str, object], body["item_snapshot"])["flight_number"] == "NA210"


@pytest.mark.asyncio
async def test_booking_quote_for_hotel_prices_rooms_and_nights(
    seeded_catalog_app: FastAPI,
) -> None:
    room_id = _seeded_id("room", "1:Standard King")
    status, body, _headers = await _get(
        seeded_catalog_app,
        f"/api/v1/booking-items/HOTEL/{room_id}?quantity=2&guests=3"
        + "&start_date=2027-06-01&end_date=2027-06-04",
    )

    assert status == 200
    assert body["item_type"] == "HOTEL"
    assert body["unit_price"] == "100.00"
    assert body["total_price"] == "600.00"
    assert body["currency"] == "GBP"
    snapshot = cast(dict[str, object], body["item_snapshot"])
    assert snapshot["room_type"] == "Standard King"
    assert cast(dict[str, object], snapshot["hotel"])["city"] == "London"


@pytest.mark.asyncio
async def test_booking_quote_for_package_derives_end_date_from_duration(
    seeded_catalog_app: FastAPI,
) -> None:
    package_id = _seeded_id("holiday", "package-01")
    status, body, _headers = await _get(
        seeded_catalog_app,
        f"/api/v1/booking-items/PACKAGE/{package_id}?quantity=2"
        + "&start_date=2026-11-01",
    )

    assert status == 200
    assert body["item_type"] == "PACKAGE"
    assert body["start_date"] == "2026-11-01"
    assert body["end_date"] == "2026-11-04"
    assert body["unit_price"] == "450.00"
    assert body["total_price"] == "900.00"
    assert cast(dict[str, object], body["item_snapshot"])["destination"] == "London"


@pytest.mark.asyncio
async def test_booking_item_missing_returns_safe_not_found_error(
    seeded_catalog_app: FastAPI,
) -> None:
    missing_id = UUID(int=0)
    status, body, headers = await _get(
        seeded_catalog_app,
        f"/api/v1/booking-items/FLIGHT/{missing_id}?quantity=1",
    )

    assert status == 404
    error = cast(dict[str, object], body["error"])
    assert error["code"] == "NOT_FOUND"
    assert error["correlation_id"] == headers["x-correlation-id"]


@pytest.mark.asyncio
async def test_booking_item_unavailable_quantity_returns_conflict(
    seeded_catalog_app: FastAPI,
) -> None:
    unavailable_id = _seeded_id("flight", "CS:212:2027-06-01T07:00:00+00:00:BUSINESS")
    status, body, headers = await _get(
        seeded_catalog_app,
        f"/api/v1/booking-items/FLIGHT/{unavailable_id}?quantity=1",
    )

    assert status == 409
    error = cast(dict[str, object], body["error"])
    assert error["code"] == "BOOKING_NOT_AVAILABLE"
    assert error["correlation_id"] == headers["x-correlation-id"]


@pytest.mark.asyncio
async def test_booking_inventory_reservation_is_protected_and_idempotent(
    seeded_catalog_app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "booking_service_token", SecretStr("booking-secret"))
    booking_id = uuid4()
    flight_id = _seeded_id("flight", "NA:210:2027-06-01T07:00:00+00:00:ECONOMY")
    payload = {
        "booking_id": str(booking_id),
        "items": [
            {"item_type": "FLIGHT", "source_item_id": str(flight_id), "quantity": 1}
        ],
    }
    async with AsyncClient(
        transport=ASGITransport(app=seeded_catalog_app), base_url="http://testserver"
    ) as client:
        denied = await client.post(
            "/api/v1/booking-reservations",
            json=payload,
            headers={
                "Idempotency-Key": "reserve-denied",
                "X-Booking-Service-Token": "wrong-secret",
            },
        )
        assert denied.status_code == 403

        headers = {
            "Idempotency-Key": "reserve-once",
            "X-Booking-Service-Token": "booking-secret",
        }
        first = await client.post(
            "/api/v1/booking-reservations", json=payload, headers=headers
        )
        replay = await client.post(
            "/api/v1/booking-reservations", json=payload, headers=headers
        )
        released = await client.post(
            f"/api/v1/booking-reservations/{booking_id}/release",
            headers={
                "Idempotency-Key": "release-once",
                "X-Booking-Service-Token": "booking-secret",
            },
        )
        released_again = await client.post(
            f"/api/v1/booking-reservations/{booking_id}/release",
            headers={
                "Idempotency-Key": "release-retry",
                "X-Booking-Service-Token": "booking-secret",
            },
        )
        recovered = await client.post(
            "/api/v1/booking-reservations", json=payload, headers=headers
        )

    assert (
        first.status_code
        == replay.status_code
        == released.status_code
        == released_again.status_code
        == recovered.status_code
        == 200
    )
    assert first.json()["status"] == replay.json()["status"] == "ACTIVE"
    assert released.json()["status"] == "RELEASED"
    assert released_again.json()["status"] == "RELEASED"
    assert recovered.json()["status"] == "ACTIVE"


def test_seed_is_idempotent_and_meets_minimum_record_counts() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        first = seed_catalog(session)
        second = seed_catalog(session)
        counts = {
            "airports": session.scalar(select(func.count(Airport.id))),
            "airlines": session.scalar(select(func.count(Airline.id))),
            "flights": session.scalar(select(func.count(Flight.id))),
            "hotels": session.scalar(select(func.count(Hotel.id))),
            "rooms": session.scalar(select(func.count(Room.id))),
            "holiday_packages": session.scalar(select(func.count(HolidayPackage.id))),
            "promotions": session.scalar(select(func.count(Promotion.id))),
        }
        packages = list(session.scalars(select(HolidayPackage)))
    engine.dispose()

    assert first == second
    assert counts == {
        "airports": 12,
        "airlines": 5,
        "flights": 90,
        "hotels": 17,
        "rooms": 32,
        "holiday_packages": 22,
        "promotions": 10,
    }
    assert sum(package.is_featured for package in packages) == 8
    assert sum(package.flexible_dates for package in packages) == 18
    assert {"spring", "summer", "autumn", "winter"} <= {
        tag for package in packages for tag in (package.season_tags or "").split(",")
    }
    package_start_dates = [
        package.available_from for package in packages if package.available_from
    ]
    package_end_dates = [
        package.available_until for package in packages if package.available_until
    ]
    assert min(package_start_dates) == date(2026, 10, 1)
    assert max(package_end_dates) == date(2027, 12, 31)
