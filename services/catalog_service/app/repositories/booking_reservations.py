"""Atomic inventory reservation, confirmation, and release operations."""

import hashlib
import json
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db.models import (
    CatalogBookingReservation,
    Flight,
    HolidayPackage,
    Room,
)

ItemType = Literal["FLIGHT", "HOTEL", "PACKAGE"]


class ReservationError(Exception):
    """Safe Catalog reservation failure suitable for the API envelope."""

    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code: str = code
        self.message: str = message
        self.status_code: int = status_code


def _positive_quantity(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ReservationError(
            "VALIDATION_ERROR", "Inventory quantity must be a positive integer.", 422
        )
    return value


def _fingerprint(items: list[dict[str, object]]) -> str:
    serialized = json.dumps(items, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def _normalized_items(items: list[dict[str, object]]) -> list[dict[str, object]]:
    quantities: dict[tuple[str, str], int] = {}
    for item in items:
        item_type = str(item["item_type"])
        source_item_id = str(UUID(str(item["source_item_id"])))
        quantity = _positive_quantity(item["quantity"])
        key = (item_type, source_item_id)
        quantities[key] = quantities.get(key, 0) + quantity
    return [
        {"item_type": item_type, "source_item_id": item_id, "quantity": quantity}
        for (item_type, item_id), quantity in sorted(quantities.items())
    ]


def reserve_inventory(
    session: Session,
    *,
    booking_id: UUID,
    idempotency_key: str,
    items: list[dict[str, object]],
) -> CatalogBookingReservation:
    """Lock and decrement flight/room inventory in one Catalog transaction."""
    normalized = _normalized_items(items)
    fingerprint = _fingerprint(normalized)
    existing = session.scalar(
        select(CatalogBookingReservation)
        .where(CatalogBookingReservation.booking_id == booking_id)
        .with_for_update()
    )
    if existing is not None:
        same_operation = (
            existing.idempotency_key == idempotency_key
            and existing.request_fingerprint == fingerprint
        )
        if same_operation and existing.status in {"ACTIVE", "CONFIRMED"}:
            return existing
        if not same_operation or existing.status != "RELEASED":
            raise ReservationError(
                "IDEMPOTENCY_CONFLICT",
                "The booking already has a different inventory reservation.",
                409,
            )
    key_record = session.scalar(
        select(CatalogBookingReservation).where(
            CatalogBookingReservation.idempotency_key == idempotency_key
        )
    )
    if key_record is not None and key_record is not existing:
        raise ReservationError(
            "IDEMPOTENCY_CONFLICT", "The reservation key is already in use.", 409
        )

    for item in normalized:
        item_id = UUID(str(item["source_item_id"]))
        quantity = _positive_quantity(item["quantity"])
        item_type = str(item["item_type"])
        if item_type == "FLIGHT":
            inventory = session.scalar(
                select(Flight).where(Flight.id == item_id).with_for_update()
            )
            if inventory is None:
                raise ReservationError("NOT_FOUND", "Flight was not found.", 404)
            if inventory.available_seats < quantity:
                raise ReservationError(
                    "BOOKING_NOT_AVAILABLE",
                    "Flight seats are no longer available.",
                    409,
                )
            inventory.available_seats -= quantity
        elif item_type == "HOTEL":
            inventory_room = session.scalar(
                select(Room).where(Room.id == item_id).with_for_update()
            )
            if inventory_room is None:
                raise ReservationError("NOT_FOUND", "Hotel room was not found.", 404)
            if inventory_room.available_rooms < quantity:
                raise ReservationError(
                    "BOOKING_NOT_AVAILABLE", "Hotel rooms are no longer available.", 409
                )
            inventory_room.available_rooms -= quantity
        elif item_type == "PACKAGE":
            package = session.scalar(
                select(HolidayPackage).where(HolidayPackage.id == item_id)
            )
            if package is None:
                raise ReservationError(
                    "NOT_FOUND", "Holiday package was not found.", 404
                )
        else:
            raise ReservationError("VALIDATION_ERROR", "Unknown inventory type.", 422)

    if existing is None:
        reservation = CatalogBookingReservation(
            booking_id=booking_id,
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            status="ACTIVE",
            item_allocations=normalized,
        )
        session.add(reservation)
    else:
        reservation = existing
        reservation.status = "ACTIVE"
        reservation.release_idempotency_key = None
        reservation.item_allocations = normalized
        reservation.updated_at = datetime.now(UTC)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise ReservationError(
            "IDEMPOTENCY_CONFLICT", "The inventory reservation already exists.", 409
        ) from None
    session.refresh(reservation)
    return reservation


def confirm_inventory(
    session: Session, *, booking_id: UUID, idempotency_key: str
) -> CatalogBookingReservation:
    """Mark a live inventory hold confirmed without changing its allocation."""
    reservation = session.scalar(
        select(CatalogBookingReservation)
        .where(CatalogBookingReservation.booking_id == booking_id)
        .with_for_update()
    )
    if reservation is None:
        raise ReservationError("NOT_FOUND", "Inventory reservation was not found.", 404)
    if reservation.status == "CONFIRMED":
        if reservation.confirm_idempotency_key == idempotency_key:
            return reservation
        raise ReservationError(
            "IDEMPOTENCY_CONFLICT", "Reservation was confirmed with another key.", 409
        )
    if reservation.status != "ACTIVE":
        raise ReservationError(
            "INVALID_STATE_TRANSITION", "Released inventory cannot be confirmed.", 409
        )
    reservation.status = "CONFIRMED"
    reservation.confirm_idempotency_key = idempotency_key
    reservation.updated_at = datetime.now(UTC)
    session.commit()
    session.refresh(reservation)
    return reservation


def release_inventory(
    session: Session, *, booking_id: UUID, idempotency_key: str
) -> CatalogBookingReservation:
    """Restore each recorded allocation exactly once and mark it released."""
    reservation = session.scalar(
        select(CatalogBookingReservation)
        .where(CatalogBookingReservation.booking_id == booking_id)
        .with_for_update()
    )
    if reservation is None:
        raise ReservationError("NOT_FOUND", "Inventory reservation was not found.", 404)
    if reservation.status == "RELEASED":
        return reservation
    for item in reservation.item_allocations:
        item_id = UUID(str(item["source_item_id"]))
        quantity = _positive_quantity(item["quantity"])
        item_type = str(item["item_type"])
        if item_type == "FLIGHT":
            inventory = session.scalar(
                select(Flight).where(Flight.id == item_id).with_for_update()
            )
            if inventory is None:
                raise ReservationError(
                    "NOT_FOUND", "Reserved flight was not found.", 404
                )
            inventory.available_seats += quantity
        elif item_type == "HOTEL":
            inventory_room = session.scalar(
                select(Room).where(Room.id == item_id).with_for_update()
            )
            if inventory_room is None:
                raise ReservationError(
                    "NOT_FOUND", "Reserved hotel room was not found.", 404
                )
            inventory_room.available_rooms += quantity
    reservation.status = "RELEASED"
    reservation.release_idempotency_key = idempotency_key
    reservation.updated_at = datetime.now(UTC)
    session.commit()
    session.refresh(reservation)
    return reservation
