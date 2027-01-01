"""Deterministic rule-based intents for the owner-scoped booking chat."""

import re
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy.orm import Session

from ..api.routes import booking_response
from ..db.models import BookingStatus
from ..repositories.booking_repo import (
    get_booking_by_reference,
    list_bookings,
    list_upcoming_bookings,
)
from ..schemas.booking import BookingResponse
from ..schemas.chat import ChatResponse

LIST_INTENTS = (
    "my bookings",
    "list bookings",
    "list my bookings",
    "show bookings",
    "show my bookings",
    "current bookings",
    "bookings",
    "what have i booked",
)
# References are ten uppercase letters/digits, or "DEMO-AI-" plus ten.
_REFERENCE_PATTERN = re.compile(
    r"\b(DEMO-AI-[A-Z0-9]{10}|[A-Z0-9]{10})\b", re.IGNORECASE
)
_UPCOMING_PATTERN = re.compile(r"\b(?:upcoming|future|next|soon|coming up)\b")
_BOOKING_NOUN_PATTERN = re.compile(
    r"\b(?:booking|bookings|trip|trips|reservation|reservations)\b"
)
_PLURAL_BOOKING_NOUN_PATTERN = re.compile(r"\b(?:bookings|trips|reservations)\b")
# Status keywords map to BookingStatus enum values
_STATUS_KEYWORDS = {
    "pending": BookingStatus.PENDING,
    "confirmed": BookingStatus.CONFIRMED,
    "cancelled": BookingStatus.CANCELLED,
    "canceled": BookingStatus.CANCELLED,
    "failed": BookingStatus.FAILED,
    "completed": BookingStatus.COMPLETED,
}

HELP_REPLY = (
    "I can find your next trip, list your bookings, or look up a booking "
    'reference. Try "what is my next trip?", "my bookings", or '
    '"show booking ABCDE12345".'
)
EMPTY_LIST_REPLY = "You have no bookings yet. Ask me to list them any time."
NO_UPCOMING_REPLY = (
    "You don't have any upcoming bookings. I can list your past bookings or "
    "look up a booking reference."
)
NOT_FOUND_REPLY = (
    "I couldn't find a booking with that reference. Check the ten-character "
    "code shown on your booking confirmation and try again."
)


@dataclass(slots=True)
class _ParsedMessage:
    intent: str
    booking_reference: str | None = None
    status: BookingStatus | None = None
    limit: int = 10


def _parse(message: str) -> _ParsedMessage:
    """Classify a user message without any external service calls."""
    normalized = " ".join(message.lower().split())
    reference_match = _REFERENCE_PATTERN.search(message)
    reference = reference_match.group(1).upper() if reference_match else None
    if reference is not None:
        return _ParsedMessage("detail", reference)

    if (
        _UPCOMING_PATTERN.search(normalized)
        and _BOOKING_NOUN_PATTERN.search(normalized)
    ):
        singular_request = (
            re.search(r"\bnext\b", normalized) is not None
            or not _PLURAL_BOOKING_NOUN_PATTERN.search(normalized)
        )
        return _ParsedMessage("upcoming", limit=1 if singular_request else 10)

    # Check for status filter in list intents
    status = None
    for keyword, status_enum in _STATUS_KEYWORDS.items():
        if keyword in normalized:
            status = status_enum
            break

    if any(intent in normalized for intent in LIST_INTENTS):
        return _ParsedMessage("list", status=status)
    return _ParsedMessage("help")


def answer(session: Session, user_id: UUID, message: str) -> ChatResponse:
    """Answer one chat message using only the caller's own bookings."""
    parsed = _parse(message)
    if parsed.intent == "list":
        bookings, _total = list_bookings(
            session,
            user_id,
            status=parsed.status,
            booking_type=None,
            from_date=None,
            to_date=None,
            page=1,
            page_size=10,
        )
        if not bookings:
            return ChatResponse(reply=EMPTY_LIST_REPLY, bookings=[])
        responses = [booking_response(b) for b in bookings]
        if _total > len(responses):
            reply = (
                f"Here are your {len(responses)} most recent bookings "
                f"out of {_total}."
            )
        elif len(responses) == 1:
            reply = "I found one booking. Here it is."
        else:
            reply = f"I found {len(responses)} bookings. Here they are."
        return ChatResponse(reply=reply, bookings=responses)
    if parsed.intent == "upcoming":
        bookings, total = list_upcoming_bookings(
            session,
            user_id,
            from_date=date.today(),
            limit=parsed.limit,
        )
        if not bookings:
            return ChatResponse(reply=NO_UPCOMING_REPLY, bookings=[])
        responses = [booking_response(b) for b in bookings]
        if parsed.limit == 1:
            return _detail_response(responses[0], next_booking=True)
        if total > len(responses):
            reply = (
                f"Here are your next {len(responses)} of {total} upcoming bookings, "
                "ordered by travel date."
            )
        elif total == 1:
            reply = "I found one upcoming booking."
        else:
            reply = f"I found {total} upcoming bookings, ordered by travel date."
        return ChatResponse(reply=reply, bookings=responses)
    if parsed.intent == "detail":
        assert parsed.booking_reference is not None
        booking = get_booking_by_reference(session, parsed.booking_reference, user_id)
        if booking is None:
            return ChatResponse(reply=NOT_FOUND_REPLY)
        return _detail_response(booking_response(booking))
    return ChatResponse(reply=HELP_REPLY)


def _detail_response(
    booking: BookingResponse, *, next_booking: bool = False
) -> ChatResponse:
    """Render one owned booking as a single-line summary plus structured data."""
    names = [
        str(
            item.item_snapshot.get(
                "display_name", item.item_snapshot.get("name", item.item_type.value)
            )
        )
        for item in booking.items
    ]
    status = booking.status.value.lower()
    if next_booking:
        intro = (
            f"Your next booking is {booking.booking_reference} "
            f"({booking.booking_type.value}) and is {status}."
        )
    else:
        intro = (
            f"Booking {booking.booking_reference} ({booking.booking_type.value}) "
            f"is {status}."
        )
    reply = (
        f"{intro} "
        f"Dates: {booking.start_date} to {booking.end_date}. "
        f"Total: {booking.total_amount:.2f} {booking.currency} "
        f"(credit applied: {booking.promotional_credit_amount:.2f}). "
        f"Items: {', '.join(names) if names else 'none'}."
    )
    return ChatResponse(reply=reply, bookings=[booking])
