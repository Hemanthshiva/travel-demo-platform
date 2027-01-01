"""Catalog-backed quote creation and expiry handling."""

import logging
from datetime import UTC, date, timedelta
from decimal import Decimal
from typing import cast
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy.orm import Session

from ..clients.catalog import CatalogBookingItem
from ..clients.protocols import CatalogGateway
from ..core.config import get_settings
from ..core.errors import BookingError
from ..db.models import BookingItemType, BookingQuote, BookingType, utc_now
from ..repositories.booking_repo import get_quote
from ..schemas.booking import (
    DemoFlightSnapshot,
    DemoHolidayPackageSnapshot,
    DemoHotelSnapshot,
    QuoteRequest,
    QuoteResponse,
)

logger = logging.getLogger(__name__)


def _traveller_count(request: QuoteRequest) -> int:
    return sum(
        traveller.traveller_type.value != "INFANT" for traveller in request.travellers
    )


def _snapshot(result: CatalogBookingItem, quantity: int) -> dict[str, object]:
    """Serialize Catalog's server-owned details for durable JSON snapshots."""
    return cast(
        dict[str, object],
        jsonable_encoder(
            {
                "item_type": result.item_type.value,
                "source_item_id": str(result.source_item_id),
                "display_name": result.display_name,
                "quantity": quantity,
                "unit_price": result.unit_price,
                "total_price": result.total_price,
                "currency": result.currency,
                "start_date": result.start_date,
                "end_date": result.end_date,
                "item_snapshot": result.item_snapshot,
            }
        ),
    )


def _demo_package_result(
    item_id: str,
    item_snapshot: dict[str, object] | None,
    quantity: int,
    start_date: date,
    end_date: date | None,
) -> CatalogBookingItem:
    """Build a quote line only from a validated, explicitly demo AI snapshot."""
    try:
        package = DemoHolidayPackageSnapshot.model_validate(item_snapshot)
    except (ValidationError, TypeError, ValueError):
        raise BookingError(
            "VALIDATION_ERROR", "The AI demo package snapshot is invalid.", 422
        ) from None
    logger.info(
        "Booking AI-generated holiday demo package: %s",
        package.name,
        extra={"booking_type": "DEMO_AI_PACKAGE"},
    )
    if item_id != package.id:
        raise BookingError(
            "VALIDATION_ERROR",
            "The AI demo package ID does not match its snapshot.",
            422,
        )
    if start_date != package.start_date or end_date != package.end_date:
        raise BookingError(
            "BOOKING_NOT_AVAILABLE",
            "The selected dates do not match the demo package itinerary.",
            409,
        )
    snapshot = cast(dict[str, object], package.model_dump(mode="json"))
    return CatalogBookingItem(
        item_type=BookingItemType.PACKAGE,
        source_item_id=UUID(package.id[3:]),
        display_name=package.name,
        unit_price=package.price,
        currency=package.currency,
        total_price=package.price * quantity,
        start_date=package.start_date,
        end_date=package.end_date,
        item_snapshot=snapshot,
    )


def _demo_flight_result(
    item_id: str,
    item_snapshot: dict[str, object] | None,
    quantity: int,
    start_date: date,
) -> CatalogBookingItem:
    """Build a priced flight line from a validated AI flight demo snapshot."""
    try:
        flight = DemoFlightSnapshot.model_validate(item_snapshot)
    except (ValidationError, TypeError, ValueError):
        raise BookingError(
            "VALIDATION_ERROR", "The AI demo flight snapshot is invalid.", 422
        ) from None
    if item_id != flight.id or start_date != flight.departure_time.date():
        raise BookingError(
            "BOOKING_NOT_AVAILABLE",
            "The selected date does not match the demo flight itinerary.",
            409,
        )
    snapshot = cast(dict[str, object], flight.model_dump(mode="json"))
    return CatalogBookingItem(
        item_type=BookingItemType.FLIGHT,
        source_item_id=UUID(flight.id[3:]),
        display_name=(
            f"{flight.airline_name} {flight.flight_number}: "
            f"{flight.origin.city} to {flight.destination.city}"
        ),
        unit_price=flight.price,
        currency=flight.currency,
        total_price=flight.price * quantity,
        start_date=flight.departure_time.date(),
        end_date=flight.arrival_time.date(),
        item_snapshot=snapshot,
    )


def _demo_hotel_result(
    item_id: str,
    item_snapshot: dict[str, object] | None,
    quantity: int,
    start_date: date,
    end_date: date | None,
) -> CatalogBookingItem:
    """Build a priced stay line from a validated AI hotel demo snapshot."""
    try:
        hotel = DemoHotelSnapshot.model_validate(item_snapshot)
    except (ValidationError, TypeError, ValueError):
        raise BookingError(
            "VALIDATION_ERROR", "The AI demo hotel snapshot is invalid.", 422
        ) from None
    if (
        item_id != hotel.id
        or start_date != hotel.check_in
        or end_date != hotel.check_out
    ):
        raise BookingError(
            "BOOKING_NOT_AVAILABLE",
            "The selected dates do not match the demo hotel stay.",
            409,
        )
    nightly_price = hotel.lowest_nightly_price
    unit_price = nightly_price * (hotel.check_out - hotel.check_in).days
    snapshot = cast(dict[str, object], hotel.model_dump(mode="json"))
    return CatalogBookingItem(
        item_type=BookingItemType.HOTEL,
        source_item_id=UUID(hotel.id[3:]),
        display_name=hotel.name,
        unit_price=unit_price,
        currency=hotel.currency,
        total_price=unit_price * quantity,
        start_date=hotel.check_in,
        end_date=hotel.check_out,
        item_snapshot=snapshot,
    )


def _quote_response(quote: BookingQuote) -> QuoteResponse:
    return QuoteResponse(
        quote_id=quote.id,
        items_snapshot=quote.item_snapshots,
        subtotal=quote.subtotal,
        promo_credit_max=quote.total,
        total_amount=quote.total,
        currency=quote.currency,
        expires_at=quote.expires_at,
    )


async def create_quote(
    session: Session,
    user_id: UUID,
    request: QuoteRequest,
    catalog: CatalogGateway,
    correlation_id: str,
) -> QuoteResponse:
    """Validate availability/prices and persist one expiring quote."""
    if request.start_date < date.today():
        raise BookingError(
            "BOOKING_NOT_AVAILABLE", "The travel date is in the past.", 422
        )
    if request.end_date is not None and request.end_date < request.start_date:
        raise BookingError("VALIDATION_ERROR", "The travel date range is invalid.", 422)

    guests = max(1, _traveller_count(request))
    results: list[CatalogBookingItem] = []
    item_snapshots: list[dict[str, object]] = []
    for item in request.items:
        catalog_start = (
            request.start_date
            if item.item_type in {BookingItemType.HOTEL, BookingItemType.PACKAGE}
            else None
        )
        catalog_end = (
            request.end_date if item.item_type == BookingItemType.HOTEL else None
        )
        if isinstance(item.source_item_id, str):
            if item.item_type == BookingItemType.FLIGHT:
                result = _demo_flight_result(
                    item.source_item_id,
                    item.item_snapshot,
                    item.quantity,
                    request.start_date,
                )
            elif item.item_type == BookingItemType.HOTEL:
                result = _demo_hotel_result(
                    item.source_item_id,
                    item.item_snapshot,
                    item.quantity,
                    request.start_date,
                    request.end_date,
                )
            else:
                result = _demo_package_result(
                    item.source_item_id,
                    item.item_snapshot,
                    item.quantity,
                    request.start_date,
                    request.end_date,
                )
        else:
            result = await catalog.validate_item(
                item_type=item.item_type,
                item_id=item.source_item_id,
                quantity=item.quantity,
                start_date=catalog_start,
                end_date=catalog_end,
                guests=guests,
                correlation_id=correlation_id,
            )
            if (
                result.source_item_id != item.source_item_id
                or result.item_type != item.item_type
            ):
                raise BookingError(
                    "DEPENDENCY_UNAVAILABLE", "Catalog returned an invalid item.", 503
                )
        results.append(result)
        item_snapshots.append(_snapshot(result, item.quantity))

    currencies = {result.currency for result in results}
    if len(currencies) != 1:
        raise BookingError(
            "CURRENCY_MISMATCH", "All booking items must use the same currency.", 422
        )
    computed_start = min(result.start_date for result in results)
    computed_end = max(
        result.end_date for result in results if result.end_date is not None
    )
    if computed_start != request.start_date:
        raise BookingError(
            "BOOKING_NOT_AVAILABLE",
            "The selected items do not match the requested start date.",
            409,
        )
    if request.end_date is not None and request.end_date != computed_end:
        raise BookingError(
            "BOOKING_NOT_AVAILABLE",
            "The selected items do not match the requested end date.",
            409,
        )
    if (
        request.booking_type in {BookingType.HOTEL, BookingType.COMBINED}
        and request.end_date is None
    ):
        raise BookingError(
            "VALIDATION_ERROR", "end_date is required for this booking type.", 422
        )

    subtotal = sum((result.total_price for result in results), Decimal("0.00"))
    quote = BookingQuote(
        user_id=user_id,
        booking_type=request.booking_type,
        currency=next(iter(currencies)),
        subtotal=subtotal,
        discount=Decimal("0.00"),
        total=subtotal,
        start_date=computed_start,
        end_date=computed_end,
        item_snapshots=item_snapshots,
        traveller_snapshots=[
            cast(dict[str, object], traveller.model_dump(mode="json"))
            for traveller in request.travellers
        ],
        expires_at=utc_now() + timedelta(minutes=get_settings().quote_ttl_minutes),
    )
    session.add(quote)
    session.commit()
    session.refresh(quote)
    return _quote_response(quote)


def get_owned_quote(session: Session, user_id: UUID, quote_id: UUID) -> BookingQuote:
    """Fetch an unexpired quote without revealing another owner's record."""
    quote = get_quote(session, quote_id)
    if quote is None or quote.user_id != user_id:
        raise BookingError("NOT_FOUND", "The quote was not found.", 404)
    expires = quote.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires <= utc_now():
        raise BookingError("QUOTE_EXPIRED", "The quote has expired.", 409)
    return quote
