"""Owner-checked cancellation, idempotent refund, and inventory release."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..clients.protocols import CatalogGateway, PaymentGateway
from ..core.errors import BookingError
from ..core.state_machine import transition_booking
from ..db.models import (
    Booking,
    BookingOperation,
    BookingStatus,
    OperationStatus,
    OperationType,
    utc_now,
)
from ..repositories.booking_repo import get_booking, get_operation
from .booking_orchestrator import (
    _check_operation,
    _is_demo_ai_snapshot,
    _payment_idempotency_key,
)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


async def cancel_booking(
    session: Session,
    *,
    booking_id: UUID,
    user_id: UUID,
    reason: str | None,
    idempotency_key: str,
    access_token: str,
    correlation_id: str,
    catalog: CatalogGateway,
    payment: PaymentGateway,
) -> tuple[Booking, bool]:
    """Refund and release inventory once, then cancel a pending or confirmed booking."""
    import hashlib

    fingerprint = hashlib.sha256(f"{booking_id}:{reason or ''}".encode()).hexdigest()
    booking = get_booking(session, booking_id, lock=True)
    if booking is None:
        raise BookingError("NOT_FOUND", "The booking was not found.", 404)
    if booking.user_id != user_id:
        raise BookingError("ACCESS_DENIED", "Access to this booking is denied.", 403)

    operation = get_operation(session, idempotency_key)
    replayed = operation is not None
    if operation is not None:
        _check_operation(
            operation,
            user_id=user_id,
            operation_type=OperationType.CANCEL,
            fingerprint=fingerprint,
        )
        if operation.booking_id != booking_id:
            raise BookingError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key is in use.", 409
            )
        if operation.status == OperationStatus.SUCCEEDED:
            if booking.status != BookingStatus.CANCELLED:
                raise BookingError(
                    "INTERNAL_ERROR", "The cancellation operation is incomplete.", 500
                )
            return booking, True
        if operation.status == OperationStatus.FAILED:
            raise BookingError(
                operation.error_code or "INVALID_BOOKING_STATE",
                "The original cancellation did not complete.",
                409,
            )
    else:
        if booking.status not in {BookingStatus.PENDING, BookingStatus.CONFIRMED}:
            raise BookingError(
                "INVALID_BOOKING_STATE",
                "Only pending or confirmed bookings can be cancelled.",
                409,
            )
        if booking.start_date < datetime.now(UTC).date():
            raise BookingError(
                "TRAVEL_DATE_PASSED", "This booking can no longer be cancelled.", 409
            )
        if (
            booking.status == BookingStatus.CONFIRMED
            and datetime.now(UTC) >= _as_utc(booking.cancellation_deadline)
        ):
            raise BookingError(
                "CANCELLATION_DEADLINE_PASSED",
                "The cancellation deadline has passed.",
                409,
            )
        operation = BookingOperation(
            booking=booking,
            user_id=user_id,
            operation_type=OperationType.CANCEL,
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            status=OperationStatus.PENDING,
        )
        session.add(operation)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            existing = get_operation(session, idempotency_key)
            if existing is None:
                raise BookingError(
                    "CONFLICT", "Cancellation could not be recorded.", 409
                ) from None
            _check_operation(
                existing,
                user_id=user_id,
                operation_type=OperationType.CANCEL,
                fingerprint=fingerprint,
            )
            return await cancel_booking(
                session,
                booking_id=booking_id,
                user_id=user_id,
                reason=reason,
                idempotency_key=idempotency_key,
                access_token=access_token,
                correlation_id=correlation_id,
                catalog=catalog,
                payment=payment,
            )

    payment_key = _payment_idempotency_key("refund", idempotency_key)
    if booking.payment_transaction_id is not None:
        _ = await payment.refund(
            transaction_id=booking.payment_transaction_id,
            access_token=access_token,
            idempotency_key=payment_key,
            correlation_id=correlation_id,
        )
    if any(
        not _is_demo_ai_snapshot(item.item_snapshot) for item in booking.items
    ):
        await catalog.release_reservation(
            booking_id=booking.id,
            idempotency_key=_payment_idempotency_key("release", idempotency_key),
            correlation_id=correlation_id,
        )
    transition_booking(booking, BookingStatus.CANCELLED)
    booking.updated_at = utc_now()
    operation.status = OperationStatus.SUCCEEDED
    try:
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise BookingError(
            "DEPENDENCY_UNAVAILABLE",
            "Cancellation could not be saved; retry with the same idempotency key.",
            503,
        ) from None
    session.refresh(booking)
    return booking, replayed
