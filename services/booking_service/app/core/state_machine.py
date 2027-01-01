"""Explicit, testable Booking lifecycle transition rules."""

from ..db.models import Booking, BookingStatus
from .errors import BookingError

_ALLOWED_TRANSITIONS: dict[BookingStatus, set[BookingStatus]] = {
    BookingStatus.PENDING: {
        BookingStatus.CONFIRMED,
        BookingStatus.FAILED,
        BookingStatus.CANCELLED,
    },
    BookingStatus.CONFIRMED: {BookingStatus.COMPLETED, BookingStatus.CANCELLED},
    BookingStatus.CANCELLED: set(),
    BookingStatus.FAILED: set(),
    BookingStatus.COMPLETED: set(),
}


def transition_booking(booking: Booking, target: BookingStatus) -> None:
    """Apply a permitted lifecycle transition or raise a safe 409 error."""
    if target not in _ALLOWED_TRANSITIONS[booking.status]:
        raise BookingError(
            "INVALID_STATE_TRANSITION",
            "A booking cannot transition from "
            f"{booking.status.value} to {target.value}.",
            409,
        )
    booking.status = target
