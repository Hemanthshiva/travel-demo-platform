"""Versioned public catalog read endpoints."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hmac import compare_digest
from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query

from ..core.config import settings
from ..db.models import Flight, HolidayPackage, Room
from ..repositories.booking_reservations import (
    ReservationError,
    confirm_inventory,
    release_inventory,
    reserve_inventory,
)
from ..repositories.catalog import CatalogRepository
from ..schemas.catalog import (
    AirportResponse,
    AirportSearchParams,
    AirportSummary,
    BookingItemResponse,
    BookingReservationRequest,
    BookingReservationResponse,
    FlightResponse,
    FlightSearchParams,
    HolidayCollectionParams,
    HolidayPackageResponse,
    HolidaySearchParams,
    HotelResponse,
    HotelSearchParams,
    PageResponse,
    PromotionResponse,
    PromotionSearchParams,
    page_response,
)
from .dependencies import CatalogSession

router = APIRouter(prefix="/api/v1", tags=["catalog"])


def _require_booking_service_token(token: str) -> None:
    """Restrict inventory mutations to the Booking Service identity."""
    expected = settings.booking_service_token.get_secret_value()
    if not expected or not compare_digest(token, expected):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ACCESS_DENIED",
                "message": "Booking Service authorization is required.",
            },
        )


def _utc(value: datetime) -> datetime:
    """Return an aware UTC timestamp, including values loaded from SQLite."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@router.get("/airports", response_model=PageResponse[AirportResponse])
def list_airports(
    params: Annotated[AirportSearchParams, Query()], session: CatalogSession
) -> PageResponse[AirportResponse]:
    """List airports with optional text/country filters and pagination."""
    airports, total = CatalogRepository(session).list_airports(params)
    return page_response(
        [AirportResponse.model_validate(airport) for airport in airports],
        total,
        params.page,
        params.page_size,
    )


@router.get("/airports/{code}", response_model=AirportResponse)
def get_airport(code: str, session: CatalogSession) -> AirportResponse:
    """Return an airport by its three-letter code."""
    airport = CatalogRepository(session).airport_by_code(code)
    if airport is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Airport was not found."},
        )
    return AirportResponse.model_validate(airport)


@router.get("/flights/search", response_model=PageResponse[FlightResponse])
def search_flights(
    params: Annotated[FlightSearchParams, Query()], session: CatalogSession
) -> PageResponse[FlightResponse]:
    """Search dated flight inventory using route, date, and price filters."""
    flights, total = CatalogRepository(session).search_flights(params)
    items = [
        FlightResponse(
            source_item_id=flight.id,
            flight_number=flight.flight_number,
            airline_code=flight.airline.code,
            airline_name=flight.airline.name,
            origin=AirportSummary.model_validate(flight.origin_airport),
            destination=AirportSummary.model_validate(flight.destination_airport),
            departure_time=_utc(flight.departure_time),
            arrival_time=_utc(flight.arrival_time),
            duration_minutes=flight.duration_minutes,
            stops=flight.stops,
            cabin_class=flight.cabin_class,
            available_seats=flight.available_seats,
            price=flight.price,
            currency=flight.currency,
        )
        for flight in flights
    ]
    return page_response(items, total, params.page, params.page_size)


@router.get("/hotels/search", response_model=PageResponse[HotelResponse])
def search_hotels(
    params: Annotated[HotelSearchParams, Query()], session: CatalogSession
) -> PageResponse[HotelResponse]:
    """Search hotels and matching room inventory."""
    hotels, total = CatalogRepository(session).search_hotels(params)
    items = [
        HotelResponse(
            source_item_id=row.source_item_id,
            name=row.hotel.name,
            city=row.hotel.city,
            country=row.hotel.country,
            address=row.hotel.address,
            latitude=row.hotel.latitude,
            longitude=row.hotel.longitude,
            star_rating=row.hotel.star_rating,
            guest_rating=row.hotel.guest_rating,
            description=row.hotel.description,
            amenities=sorted(amenity.amenity for amenity in row.hotel.amenities),
            lowest_nightly_price=row.lowest_price,
            currency=row.currency,
        )
        for row in hotels
    ]
    return page_response(items, total, params.page, params.page_size)


@router.get("/holidays/featured", response_model=PageResponse[HolidayPackageResponse])
def featured_holidays(
    params: Annotated[HolidayCollectionParams, Query()], session: CatalogSession
) -> PageResponse[HolidayPackageResponse]:
    """Return editor-picked homepage packages ordered by popularity."""
    packages, total = CatalogRepository(session).list_holiday_packages(
        params, featured_only=True
    )
    return page_response(
        [HolidayPackageResponse.model_validate(package) for package in packages],
        total,
        params.page,
        params.page_size,
    )


@router.get("/holidays/popular", response_model=PageResponse[HolidayPackageResponse])
def popular_holidays(
    params: Annotated[HolidayCollectionParams, Query()], session: CatalogSession
) -> PageResponse[HolidayPackageResponse]:
    """Return popular packages ordered by popularity and then rating."""
    packages, total = CatalogRepository(session).list_holiday_packages(
        params, featured_only=False
    )
    return page_response(
        [HolidayPackageResponse.model_validate(package) for package in packages],
        total,
        params.page,
        params.page_size,
    )


@router.get("/holidays/search", response_model=PageResponse[HolidayPackageResponse])
def search_holidays(
    params: Annotated[HolidaySearchParams, Query()], session: CatalogSession
) -> PageResponse[HolidayPackageResponse]:
    """Search holiday packages by destination, dates, duration, price, and rating."""
    packages, total = CatalogRepository(session).search_holidays(params)
    return page_response(
        [HolidayPackageResponse.model_validate(package) for package in packages],
        total,
        params.page,
        params.page_size,
    )


@router.post("/booking-reservations", response_model=BookingReservationResponse)
def post_booking_reservation(
    body: BookingReservationRequest,
    session: CatalogSession,
    idempotency_key: Annotated[
        str,
        Header(
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
            pattern=r"^[\x21-\x7e]+$",
        ),
    ],
    booking_service_token: Annotated[str, Header(alias="X-Booking-Service-Token")],
) -> BookingReservationResponse:
    """Atomically reserve catalog-owned flight seats and hotel rooms."""
    _require_booking_service_token(booking_service_token)
    try:
        reservation = reserve_inventory(
            session,
            booking_id=body.booking_id,
            idempotency_key=idempotency_key,
            items=[item.model_dump(mode="json") for item in body.items],
        )
    except ReservationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from None
    return BookingReservationResponse(
        booking_id=reservation.booking_id,
        status=cast(Literal["ACTIVE", "CONFIRMED", "RELEASED"], reservation.status),
    )


@router.post(
    "/booking-reservations/{booking_id}/confirm",
    response_model=BookingReservationResponse,
)
def post_booking_reservation_confirm(
    booking_id: UUID,
    session: CatalogSession,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=128),
    ],
    booking_service_token: Annotated[str, Header(alias="X-Booking-Service-Token")],
) -> BookingReservationResponse:
    """Mark a reservation confirmed while keeping its inventory allocation."""
    _require_booking_service_token(booking_service_token)
    try:
        reservation = confirm_inventory(
            session, booking_id=booking_id, idempotency_key=idempotency_key
        )
    except ReservationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from None
    return BookingReservationResponse(
        booking_id=reservation.booking_id,
        status=cast(Literal["ACTIVE", "CONFIRMED", "RELEASED"], reservation.status),
    )


@router.post(
    "/booking-reservations/{booking_id}/release",
    response_model=BookingReservationResponse,
)
def post_booking_reservation_release(
    booking_id: UUID,
    session: CatalogSession,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=128),
    ],
    booking_service_token: Annotated[str, Header(alias="X-Booking-Service-Token")],
) -> BookingReservationResponse:
    """Restore the exact flight/room quantities held by a booking."""
    _require_booking_service_token(booking_service_token)
    try:
        reservation = release_inventory(
            session, booking_id=booking_id, idempotency_key=idempotency_key
        )
    except ReservationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from None
    return BookingReservationResponse(
        booking_id=reservation.booking_id,
        status=cast(Literal["ACTIVE", "CONFIRMED", "RELEASED"], reservation.status),
    )


@router.get("/booking-items/{item_type}/{item_id}", response_model=BookingItemResponse)
def get_booking_item(
    item_type: Literal["FLIGHT", "HOTEL", "PACKAGE"],
    item_id: UUID,
    quantity: Annotated[int, Query(ge=1, le=9)],
    session: CatalogSession,
    start_date: date | None = None,
    end_date: date | None = None,
    guests: Annotated[int, Query(ge=1, le=20)] = 1,
) -> BookingItemResponse:
    """Return a safe quote for a single item using Catalog-owned inventory."""
    if item_type == "HOTEL" and (start_date is None or end_date is None):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "Hotel bookings require start_date and end_date.",
            },
        )
    if item_type == "PACKAGE" and start_date is None:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "Package bookings require start_date.",
            },
        )
    if item_type == "HOTEL" and start_date is not None and end_date is not None:
        if end_date <= start_date:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "VALIDATION_ERROR",
                    "message": "end_date must be later than start_date.",
                },
            )

    repository = CatalogRepository(session)
    item = repository.booking_item(item_type, item_id)
    if item is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Booking item was not found."},
        )

    if item_type == "FLIGHT":
        if not isinstance(item, Flight):
            raise AssertionError("Catalog returned an unexpected booking item type")
        flight = item
        if flight.available_seats < quantity:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "BOOKING_NOT_AVAILABLE",
                    "message": "The requested booking is not available.",
                },
            )
        departure = _utc(flight.departure_time)
        arrival = _utc(flight.arrival_time)
        unit_price = flight.price
        booking_start = departure.date()
        booking_end = arrival.date()
        display_name = (
            f"{flight.flight_number}: {flight.origin_airport.code} to "
            f"{flight.destination_airport.code}"
        )
        snapshot: dict[str, object] = {
            "flight_number": flight.flight_number,
            "airline_code": flight.airline.code,
            "airline_name": flight.airline.name,
            "origin": {
                "code": flight.origin_airport.code,
                "name": flight.origin_airport.name,
                "city": flight.origin_airport.city,
                "country": flight.origin_airport.country,
            },
            "destination": {
                "code": flight.destination_airport.code,
                "name": flight.destination_airport.name,
                "city": flight.destination_airport.city,
                "country": flight.destination_airport.country,
            },
            "departure_time": departure,
            "arrival_time": arrival,
            "duration_minutes": flight.duration_minutes,
            "stops": flight.stops,
            "cabin_class": flight.cabin_class,
            "unit_price": unit_price,
            "currency": flight.currency,
        }
        currency = flight.currency
    elif item_type == "HOTEL":
        if not isinstance(item, Room):
            raise AssertionError("Catalog returned an unexpected booking item type")
        room = item
        if room.available_rooms < quantity or room.capacity * quantity < guests:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "BOOKING_NOT_AVAILABLE",
                    "message": "The requested booking is not available.",
                },
            )
        assert start_date is not None and end_date is not None
        nights = (end_date - start_date).days
        unit_price = room.nightly_price
        booking_start = start_date
        booking_end = end_date
        display_name = f"{room.hotel.name} - {room.room_type}"
        snapshot = {
            "hotel": {
                "name": room.hotel.name,
                "city": room.hotel.city,
                "country": room.hotel.country,
                "address": room.hotel.address,
                "star_rating": room.hotel.star_rating,
                "guest_rating": room.hotel.guest_rating,
                "description": room.hotel.description,
                "amenities": sorted(
                    amenity.amenity for amenity in room.hotel.amenities
                ),
            },
            "room_type": room.room_type,
            "capacity_per_room": room.capacity,
            "nightly_price": unit_price,
            "currency": room.currency,
            "refundable": room.refundable,
            "nights": nights,
        }
        currency = room.currency
    else:
        if not isinstance(item, HolidayPackage):
            raise AssertionError("Catalog returned an unexpected booking item type")
        package = item
        assert start_date is not None
        if (
            package.available_from is not None and start_date < package.available_from
        ) or (
            package.available_until is not None and start_date > package.available_until
        ):
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "BOOKING_NOT_AVAILABLE",
                    "message": "The requested booking is not available.",
                },
            )
        unit_price = package.price
        booking_start = start_date
        booking_end = start_date + timedelta(days=package.duration_days)
        display_name = package.name
        snapshot = {
            "name": package.name,
            "destination": package.destination,
            "description": package.description,
            "duration_days": package.duration_days,
            "price": unit_price,
            "currency": package.currency,
            "rating": package.rating,
            "package_type": package.package_type,
            "included_items": package.included_items,
            "available_from": package.available_from,
            "available_until": package.available_until,
        }
        currency = package.currency

    total_price = unit_price * quantity
    if item_type == "HOTEL":
        total_price *= Decimal((booking_end - booking_start).days)
    return BookingItemResponse(
        item_type=item_type,
        source_item_id=item_id,
        display_name=display_name,
        unit_price=unit_price,
        currency=currency,
        total_price=total_price,
        start_date=booking_start,
        end_date=booking_end,
        item_snapshot=snapshot,
    )


@router.get("/promotions", response_model=PageResponse[PromotionResponse])
def list_promotions(
    params: Annotated[PromotionSearchParams, Query()], session: CatalogSession
) -> PageResponse[PromotionResponse]:
    """List currently active, in-window promotional codes."""
    promotions, total = CatalogRepository(session).list_promotions(
        params, datetime.now(UTC)
    )
    return page_response(
        [PromotionResponse.model_validate(promotion) for promotion in promotions],
        total,
        params.page,
        params.page_size,
    )
