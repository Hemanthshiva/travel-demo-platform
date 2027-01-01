"""Persistence queries for Booking Service-owned rows."""

from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db.models import (
    Booking,
    BookingOperation,
    BookingQuote,
    BookingStatus,
    BookingType,
    OperationType,
)


def get_quote(
    session: Session, quote_id: UUID, *, lock: bool = False
) -> BookingQuote | None:
    """Fetch one quote, optionally locking it while it is consumed."""
    statement = select(BookingQuote).where(BookingQuote.id == quote_id)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def get_booking(
    session: Session, booking_id: UUID, *, lock: bool = False
) -> Booking | None:
    """Fetch a booking and its line items/travellers without N+1 loads."""
    statement = (
        select(Booking)
        .where(Booking.id == booking_id)
        .options(selectinload(Booking.items), selectinload(Booking.travellers))
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def get_booking_for_user(
    session: Session, booking_id: UUID, user_id: UUID
) -> Booking | None:
    """Fetch an owned booking and its response collections."""
    return session.scalar(
        select(Booking)
        .where(Booking.id == booking_id, Booking.user_id == user_id)
        .options(selectinload(Booking.items), selectinload(Booking.travellers))
    )


def get_booking_by_quote(session: Session, quote_id: UUID) -> Booking | None:
    """Return a booking already created from this one-time quote."""
    return session.scalar(select(Booking).where(Booking.quote_id == quote_id))


def get_operation(session: Session, idempotency_key: str) -> BookingOperation | None:
    """Look up a durable idempotency operation by its client key."""
    return session.scalar(
        select(BookingOperation).where(
            BookingOperation.idempotency_key == idempotency_key
        )
    )


def get_booking_operation(
    session: Session, booking_id: UUID, operation_type: OperationType
) -> BookingOperation | None:
    """Return the durable operation of a given type for one booking."""
    return session.scalar(
        select(BookingOperation)
        .where(
            BookingOperation.booking_id == booking_id,
            BookingOperation.operation_type == operation_type,
        )
        .order_by(BookingOperation.created_at)
    )


def list_bookings(
    session: Session,
    user_id: UUID,
    *,
    status: BookingStatus | None,
    booking_type: BookingType | None,
    from_date: date | None,
    to_date: date | None,
    page: int,
    page_size: int,
) -> tuple[list[Booking], int]:
    """Return one owner's filtered and paginated booking history."""
    filters = [Booking.user_id == user_id]
    if status is not None:
        filters.append(Booking.status == status)
    if booking_type is not None:
        filters.append(Booking.booking_type == booking_type)
    if from_date is not None:
        filters.append(Booking.start_date >= from_date)
    if to_date is not None:
        filters.append(Booking.start_date <= to_date)
    total = session.scalar(select(func.count()).select_from(Booking).where(*filters))
    statement = (
        select(Booking)
        .where(*filters)
        .options(selectinload(Booking.items), selectinload(Booking.travellers))
        .order_by(Booking.created_at.desc(), Booking.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(session.scalars(statement).all()), total or 0


def list_upcoming_bookings(
    session: Session,
    user_id: UUID,
    *,
    from_date: date,
    limit: int,
) -> tuple[list[Booking], int]:
    """Return one owner's future active bookings in travel-date order."""
    filters = [
        Booking.user_id == user_id,
        Booking.start_date >= from_date,
        Booking.status.in_((BookingStatus.PENDING, BookingStatus.CONFIRMED)),
    ]
    total = session.scalar(select(func.count()).select_from(Booking).where(*filters))
    statement = (
        select(Booking)
        .where(*filters)
        .options(selectinload(Booking.items), selectinload(Booking.travellers))
        .order_by(Booking.start_date, Booking.created_at.desc(), Booking.id)
        .limit(limit)
    )
    return list(session.scalars(statement).all()), total or 0


def get_booking_by_reference(
    session: Session, booking_reference: str, user_id: UUID
) -> Booking | None:
    """Fetch one owned booking by its (uppercase) reference, or None.

    Returned bookings are never visible across users, so an unknown or
    someone else's reference is indistinguishable to the caller.
    """
    return session.scalar(
        select(Booking)
        .where(
            Booking.booking_reference == booking_reference.upper(),
            Booking.user_id == user_id,
        )
        .options(selectinload(Booking.items), selectinload(Booking.travellers))
    )
