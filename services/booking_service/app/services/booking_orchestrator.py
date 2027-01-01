"""Idempotent booking creation, retrieval, update, and compensation."""

from __future__ import annotations

import hashlib
import json
import secrets
import string
from datetime import UTC, datetime
from decimal import Decimal
from typing import cast
from uuid import UUID

from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..clients.protocols import CatalogGateway, PaymentGateway
from ..core.errors import BookingError, DependencyUnavailable
from ..core.state_machine import transition_booking
from ..db.models import (
    Booking,
    BookingItem,
    BookingItemType,
    BookingOperation,
    BookingQuote,
    BookingStatus,
    OperationStatus,
    OperationType,
    Traveller,
    TravellerType,
    utc_now,
)
from ..repositories.booking_repo import (
    get_booking,
    get_booking_by_quote,
    get_booking_operation,
    get_operation,
    get_quote,
)
from ..schemas.booking import CreateBookingRequest, PaymentSelection, TravellerInput


def _reference(*, demo_ai_package: bool = False) -> str:
    """Generate a non-sequential booking reference, marking AI demo packages."""
    alphabet = string.ascii_uppercase + string.digits
    reference = "".join(secrets.choice(alphabet) for _ in range(10))
    return f"DEMO-AI-{reference}" if demo_ai_package else reference


def _payment_idempotency_key(operation: str, key: str) -> str:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return f"booking-{operation}-{digest}"


def _fingerprint(request: CreateBookingRequest) -> str:
    """Hash canonical request data without persisting the raw mock token."""
    normalized = cast(dict[str, object], request.model_dump(mode="json"))
    payment_value = normalized.get("payment")
    if isinstance(payment_value, dict):
        payment = cast(dict[str, object], payment_value)
        token = payment.get("mock_payment_token")
        if isinstance(token, str):
            payment["mock_payment_token"] = hashlib.sha256(token.encode()).hexdigest()
    encoded = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode()).hexdigest()


def _check_operation(
    operation: BookingOperation,
    *,
    user_id: UUID,
    operation_type: OperationType,
    fingerprint: str,
) -> None:
    if (
        operation.user_id != user_id
        or operation.operation_type != operation_type
        or operation.request_fingerprint != fingerprint
    ):
        raise BookingError(
            "IDEMPOTENCY_CONFLICT",
            "The idempotency key was used for a different operation.",
            409,
        )


def _is_demo_ai_snapshot(snapshot: dict[str, object]) -> bool:
    """Recognize a validated AI demo marker on a quote line or booking snapshot."""
    item_snapshot = snapshot.get("item_snapshot")
    if not isinstance(item_snapshot, dict):
        item_snapshot = snapshot
    snapshot_type = item_snapshot.get("type")
    item_type = {
        "FLIGHT": BookingItemType.FLIGHT.value,
        "HOTEL": BookingItemType.HOTEL.value,
        "HOLIDAY": BookingItemType.PACKAGE.value,
    }.get(str(snapshot_type))
    item_id = item_snapshot.get("id")
    return (
        snapshot.get("item_type", item_type) == item_type
        and item_snapshot.get("is_demo") is True
        and isinstance(item_id, str)
        and item_id.startswith("ai_")
    )


def _catalog_booking_items(
    snapshots: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Exclude generated demos from Catalog inventory operations."""
    return [
        snapshot
        for snapshot in snapshots
        if not _is_demo_ai_snapshot(snapshot)
    ]


def _travellers_from_quote(quote: BookingQuote) -> list[dict[str, object]]:
    return quote.traveller_snapshots


def _validate_traveller_replay(
    quote: BookingQuote, request_travellers: list[TravellerInput] | None
) -> list[dict[str, object]]:
    """Ensure create cannot silently replace the people validated at quote time."""
    quoted = _travellers_from_quote(quote)
    if request_travellers is None:
        return quoted
    submitted = [
        cast(dict[str, object], traveller.model_dump(mode="json"))
        for traveller in request_travellers
    ]
    if submitted != quoted:
        raise BookingError(
            "QUOTE_MISMATCH",
            "Traveller details differ from the quoted booking.",
            409,
        )
    return quoted


def _validate_payment_selection(
    request: CreateBookingRequest, total: Decimal
) -> tuple[Decimal, Decimal]:
    """Validate credit/card composition and return stored payment portions."""
    credit = request.payment.promotional_credit_amount
    if credit > total:
        raise BookingError(
            "VALIDATION_ERROR", "Promotional credits exceed the booking total.", 422
        )
    card_amount = total - credit
    expected_method = (
        "PROMO_CREDIT"
        if credit > 0 and card_amount == 0
        else "MOCK_CARD" if credit == 0 else "COMBINED"
    )
    if request.payment.method != expected_method:
        raise BookingError(
            "VALIDATION_ERROR",
            "Payment method does not match the amount breakdown.",
            422,
        )
    if (
        card_amount > 0
        and request.payment.mock_payment_token is None
        and request.payment.demo_card_id is None
    ):
        raise BookingError(
            "VALIDATION_ERROR", "A saved demo card is required.", 422
        )
    if card_amount == 0 and (
        request.payment.mock_payment_token is not None
        or request.payment.demo_card_id is not None
    ):
        raise BookingError(
            "VALIDATION_ERROR", "Credit-only payment cannot include a card.", 422
        )
    return credit, card_amount


async def _revalidate_quote(
    quote: BookingQuote,
    traveller_snapshots: list[dict[str, object]],
    catalog: CatalogGateway,
    correlation_id: str,
) -> None:
    """Fetch live availability/prices immediately before reserving inventory."""
    guests = sum(
        str(traveller.get("traveller_type")) != TravellerType.INFANT.value
        for traveller in traveller_snapshots
    )
    for snapshot in quote.item_snapshots:
        if _is_demo_ai_snapshot(snapshot):
            continue
        try:
            item_type = BookingItemType(str(snapshot["item_type"]))
            item_id = UUID(str(snapshot["source_item_id"]))
            quantity = int(str(snapshot["quantity"]))
        except KeyError, TypeError, ValueError:
            raise BookingError(
                "INTERNAL_ERROR", "The quote item could not be validated.", 500
            ) from None
        start_date = (
            quote.start_date
            if item_type in {BookingItemType.HOTEL, BookingItemType.PACKAGE}
            else None
        )
        end_date = quote.end_date if item_type == BookingItemType.HOTEL else None
        current = await catalog.validate_item(
            item_type=item_type,
            item_id=item_id,
            quantity=quantity,
            start_date=start_date,
            end_date=end_date,
            guests=max(guests, 1),
            correlation_id=correlation_id,
        )
        old_total = Decimal(str(snapshot["total_price"]))
        if (
            current.total_price != old_total
            or current.currency != quote.currency
            or current.start_date.isoformat() != str(snapshot["start_date"])
            or (current.end_date.isoformat() if current.end_date else None)
            != snapshot["end_date"]
        ):
            raise BookingError(
                "AVAILABILITY_CHANGED",
                "Availability or price changed; request a new quote.",
                409,
            )


def _build_booking(
    quote: BookingQuote,
    user_id: UUID,
    request: CreateBookingRequest,
    credit_amount: Decimal,
    payment_amount: Decimal,
) -> Booking:
    """Create an uncommitted PENDING booking and its quote snapshots."""
    now = utc_now()
    deadline = datetime.combine(quote.start_date, datetime.min.time(), tzinfo=UTC)
    has_demo_ai_item = any(
        _is_demo_ai_snapshot(snapshot) for snapshot in quote.item_snapshots
    )
    booking = Booking(
        quote_id=quote.id,
        booking_reference=_reference(demo_ai_package=has_demo_ai_item),
        user_id=user_id,
        booking_type=quote.booking_type,
        status=BookingStatus.PENDING,
        start_date=quote.start_date,
        end_date=quote.end_date,
        total_amount=quote.total,
        promotional_credit_amount=credit_amount,
        payment_amount=payment_amount,
        currency=quote.currency,
        cancellation_deadline=deadline,
        contact_email=request.contact_email,
        created_at=now,
        updated_at=now,
    )
    booking.items = [
        BookingItem(
            item_type=BookingItemType(str(snapshot["item_type"])),
            source_item_id=UUID(str(snapshot["source_item_id"])),
            item_snapshot=snapshot,
            quantity=int(str(snapshot["quantity"])),
            unit_price=Decimal(str(snapshot["unit_price"])),
            total_price=Decimal(str(snapshot["total_price"])),
        )
        for snapshot in quote.item_snapshots
    ]
    booking.travellers = [
        Traveller(
            first_name=str(snapshot["first_name"]),
            last_name=str(snapshot["last_name"]),
            date_of_birth=(
                datetime.fromisoformat(str(snapshot["date_of_birth"])).date()
                if snapshot.get("date_of_birth")
                else None
            ),
            nationality=(
                str(snapshot["nationality"])
                if snapshot.get("nationality") is not None
                else None
            ),
            traveller_type=TravellerType(str(snapshot["traveller_type"])),
        )
        for snapshot in _travellers_from_quote(quote)
    ]
    return booking


async def _release_reservation(
    catalog: CatalogGateway, booking_id: UUID, key: str, correlation_id: str
) -> None:
    """Best-effort release after a failed payment, without masking the cause."""
    await catalog.release_reservation(
        booking_id=booking_id,
        idempotency_key=key,
        correlation_id=correlation_id,
    )


async def create_booking(
    session: Session,
    *,
    user_id: UUID,
    request: CreateBookingRequest,
    idempotency_key: str,
    access_token: str,
    correlation_id: str,
    catalog: CatalogGateway,
    payment: PaymentGateway,
) -> tuple[Booking, bool]:
    """Create one booking with a durable pending state and external compensation."""
    fingerprint = _fingerprint(request)
    operation = get_operation(session, idempotency_key)
    quote: BookingQuote | None = None
    is_replay = operation is not None

    if operation is not None:
        _check_operation(
            operation,
            user_id=user_id,
            operation_type=OperationType.CREATE,
            fingerprint=fingerprint,
        )
        booking = get_booking(session, operation.booking_id)
        if booking is None:
            raise BookingError(
                "INTERNAL_ERROR", "The booking operation is incomplete.", 500
            )
        if operation.status == OperationStatus.SUCCEEDED:
            return booking, True
        if operation.status == OperationStatus.FAILED:
            raise BookingError(
                operation.error_code or "PAYMENT_FAILED",
                "The original booking attempt did not complete.",
                operation.error_status_code or 409,
            )
        quote = get_quote(session, booking.quote_id)
        if quote is None:
            raise BookingError(
                "INTERNAL_ERROR", "The original quote was not found.", 500
            )
    else:
        quote = get_quote(session, request.quote_id, lock=True)
        if quote is None or quote.user_id != user_id:
            raise BookingError("NOT_FOUND", "The quote was not found.", 404)
        expires = quote.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=UTC)
        if expires <= utc_now():
            raise BookingError("QUOTE_EXPIRED", "The quote has expired.", 409)
        if get_booking_by_quote(session, quote.id) is not None:
            raise BookingError("CONFLICT", "This quote has already been used.", 409)
        traveller_snapshots = _validate_traveller_replay(quote, request.travellers)
        credit_amount, payment_amount = _validate_payment_selection(
            request, quote.total
        )
        await _revalidate_quote(quote, traveller_snapshots, catalog, correlation_id)
        booking = _build_booking(quote, user_id, request, credit_amount, payment_amount)
        operation = BookingOperation(
            booking=booking,
            user_id=user_id,
            operation_type=OperationType.CREATE,
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            status=OperationStatus.PENDING,
        )
        session.add(operation)
        try:
            session.commit()
            session.refresh(booking)
        except IntegrityError:
            session.rollback()
            existing = get_operation(session, idempotency_key)
            if existing is not None:
                _check_operation(
                    existing,
                    user_id=user_id,
                    operation_type=OperationType.CREATE,
                    fingerprint=fingerprint,
                )
                existing_booking = get_booking(session, existing.booking_id)
                if (
                    existing_booking is not None
                    and existing.status == OperationStatus.SUCCEEDED
                ):
                    return existing_booking, True
            raise BookingError(
                "CONFLICT", "The booking could not be created.", 409
            ) from None

    assert quote is not None
    assert operation is not None
    reservation_key = _payment_idempotency_key("reserve", idempotency_key)
    payment_key = _payment_idempotency_key("authorize", idempotency_key)
    try:
        # Catalog reservations are idempotent. Repeating this on a pending
        # operation repairs the case where the first request never reached Catalog.
        catalog_items = _catalog_booking_items(quote.item_snapshots)
        if catalog_items:
            await catalog.reserve_inventory(
                booking_id=booking.id,
                items=catalog_items,
                idempotency_key=reservation_key,
                correlation_id=correlation_id,
            )
    except BookingError as exc:
        transition_booking(booking, BookingStatus.FAILED)
        operation.status = OperationStatus.FAILED
        operation.error_code = exc.code
        operation.error_status_code = exc.status_code
        session.commit()
        raise
    except DependencyUnavailable:
        raise

    if booking.total_amount == 0:
        if _catalog_booking_items(quote.item_snapshots):
            await catalog.confirm_reservation(
                booking_id=booking.id,
                idempotency_key=reservation_key,
                correlation_id=correlation_id,
            )
        transition_booking(booking, BookingStatus.CONFIRMED)
        operation.status = OperationStatus.SUCCEEDED
        try:
            session.commit()
        except SQLAlchemyError:
            session.rollback()
            if _catalog_booking_items(quote.item_snapshots):
                await _release_reservation(
                    catalog, booking.id, reservation_key, correlation_id
                )
            raise BookingError(
                "DEPENDENCY_UNAVAILABLE", "The booking database is unavailable.", 503
            ) from None
        return booking, is_replay

    try:
        payment_result = await payment.authorize(
            booking_id=booking.id,
            user_id=user_id,
            total_amount=f"{booking.total_amount:.2f}",
            currency=booking.currency,
            payment=request.payment,
            access_token=access_token,
            idempotency_key=payment_key,
            correlation_id=correlation_id,
        )
    except BookingError as exc:
        # Keep the operation PENDING if cleanup is unavailable so a same-key
        # retry can safely re-run both idempotent Payment and Catalog operations.
        if _catalog_booking_items(quote.item_snapshots):
            await _release_reservation(
                catalog, booking.id, reservation_key, correlation_id
            )
        transition_booking(booking, BookingStatus.FAILED)
        operation.status = OperationStatus.FAILED
        operation.error_code = exc.code
        operation.error_status_code = exc.status_code
        session.commit()
        raise
    except DependencyUnavailable:
        raise

    if payment_result.status not in {"CAPTURED", "AUTHORIZED"}:
        if _catalog_booking_items(quote.item_snapshots):
            await _release_reservation(
                catalog, booking.id, reservation_key, correlation_id
            )
        transition_booking(booking, BookingStatus.FAILED)
        operation.status = OperationStatus.FAILED
        operation.error_code = "PAYMENT_FAILED"
        operation.error_status_code = 502
        session.commit()
        raise BookingError("PAYMENT_FAILED", "Payment did not complete.", 502)

    booking.payment_transaction_id = payment_result.transaction_id
    try:
        if _catalog_booking_items(quote.item_snapshots):
            await catalog.confirm_reservation(
                booking_id=booking.id,
                idempotency_key=reservation_key,
                correlation_id=correlation_id,
            )
        transition_booking(booking, BookingStatus.CONFIRMED)
        operation.status = OperationStatus.SUCCEEDED
        session.commit()
    except SQLAlchemyError, BookingError, DependencyUnavailable:
        session.rollback()
        try:
            await payment.refund(
                transaction_id=payment_result.transaction_id,
                access_token=access_token,
                idempotency_key=_payment_idempotency_key("compensate", str(booking.id)),
                correlation_id=correlation_id,
            )
        finally:
            if _catalog_booking_items(quote.item_snapshots):
                try:
                    await _release_reservation(
                        catalog, booking.id, reservation_key, correlation_id
                    )
                except DependencyUnavailable:
                    pass
        raise BookingError(
            "DEPENDENCY_UNAVAILABLE",
            "The booking could not be saved; payment compensation was attempted.",
            503,
        ) from None
    return booking, is_replay


def _payment_fingerprint(booking_id: UUID, payment: PaymentSelection) -> str:
    normalized = cast(dict[str, object], payment.model_dump(mode="json"))
    token = normalized.get("mock_payment_token")
    if isinstance(token, str):
        normalized["mock_payment_token"] = hashlib.sha256(token.encode()).hexdigest()
    encoded = json.dumps(
        {"booking_id": str(booking_id), "payment": normalized},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def _validate_retry_payment(booking: Booking, payment: PaymentSelection) -> None:
    if payment.promotional_credit_amount != booking.promotional_credit_amount:
        raise BookingError(
            "VALIDATION_ERROR",
            "The promotional credit amount cannot be changed for a pending booking.",
            422,
        )
    card_amount = booking.total_amount - booking.promotional_credit_amount
    expected_method = (
        "PROMO_CREDIT"
        if card_amount == 0 and booking.promotional_credit_amount > 0
        else "MOCK_CARD"
        if booking.promotional_credit_amount == 0
        else "COMBINED"
    )
    if payment.method != expected_method:
        raise BookingError(
            "VALIDATION_ERROR", "Payment method does not match the booking.", 422
        )
    if card_amount > 0 and (
        payment.demo_card_id is None and payment.mock_payment_token is None
    ):
        raise BookingError("VALIDATION_ERROR", "A saved demo card is required.", 422)
    if card_amount == 0 and (
        payment.demo_card_id is not None or payment.mock_payment_token is not None
    ):
        raise BookingError(
            "VALIDATION_ERROR", "Credit-only payment cannot include a card.", 422
        )


async def retry_booking_payment(
    session: Session,
    *,
    booking_id: UUID,
    user_id: UUID,
    payment_selection: PaymentSelection,
    idempotency_key: str,
    access_token: str,
    correlation_id: str,
    catalog: CatalogGateway,
    payment: PaymentGateway,
) -> tuple[Booking, bool]:
    """Retry payment for an owned pending booking without changing its quote."""
    fingerprint = _payment_fingerprint(booking_id, payment_selection)
    operation = get_operation(session, idempotency_key)
    replayed = operation is not None
    booking = get_booking(session, booking_id, lock=True)
    if booking is None:
        raise BookingError("NOT_FOUND", "The booking was not found.", 404)
    if booking.user_id != user_id:
        raise BookingError("ACCESS_DENIED", "Access to this booking is denied.", 403)

    if operation is not None:
        _check_operation(
            operation,
            user_id=user_id,
            operation_type=OperationType.PAYMENT,
            fingerprint=fingerprint,
        )
        if operation.booking_id != booking_id:
            raise BookingError(
                "IDEMPOTENCY_CONFLICT", "The idempotency key is in use.", 409
            )
        if operation.status == OperationStatus.SUCCEEDED:
            if booking.status != BookingStatus.CONFIRMED:
                raise BookingError(
                    "INTERNAL_ERROR", "The payment operation is incomplete.", 500
                )
            return booking, True
        if operation.status == OperationStatus.FAILED:
            raise BookingError(
                operation.error_code or "PAYMENT_FAILED",
                "The original payment attempt did not complete.",
                operation.error_status_code or 409,
            )
    else:
        if booking.status != BookingStatus.PENDING:
            raise BookingError(
                "INVALID_BOOKING_STATE", "Only pending bookings can be paid.", 409
            )
        if booking.start_date < datetime.now(UTC).date():
            raise BookingError(
                "TRAVEL_DATE_PASSED",
                "Payment cannot be collected after the trip has started.",
                409,
            )
        if booking.payment_transaction_id is not None:
            raise BookingError(
                "INVALID_BOOKING_STATE",
                "This booking already has a payment transaction.",
                409,
            )
        if booking.payment_amount <= 0:
            raise BookingError(
                "INVALID_BOOKING_STATE",
                "This booking does not require a card payment.",
                409,
            )
        _validate_retry_payment(booking, payment_selection)
        operation = BookingOperation(
            booking=booking,
            user_id=user_id,
            operation_type=OperationType.PAYMENT,
            idempotency_key=idempotency_key,
            request_fingerprint=fingerprint,
            status=OperationStatus.PENDING,
        )
        session.add(operation)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise BookingError(
                "CONFLICT", "The payment attempt could not be recorded.", 409
            ) from None

    if booking.status != BookingStatus.PENDING:
        raise BookingError(
            "INVALID_BOOKING_STATE", "Only pending bookings can be paid.", 409
        )
    _validate_retry_payment(booking, payment_selection)
    quote = get_quote(session, booking.quote_id)
    create_operation = get_booking_operation(
        session, booking.id, OperationType.CREATE
    )
    if quote is None or create_operation is None:
        raise BookingError(
            "INTERNAL_ERROR", "The original booking operation was not found.", 500
        )
    reservation_key = _payment_idempotency_key(
        "reserve", create_operation.idempotency_key
    )
    catalog_items = _catalog_booking_items(quote.item_snapshots)
    try:
        if catalog_items:
            await catalog.reserve_inventory(
                booking_id=booking.id,
                items=catalog_items,
                idempotency_key=reservation_key,
                correlation_id=correlation_id,
            )
    except BookingError as exc:
        operation.status = OperationStatus.FAILED
        operation.error_code = exc.code
        operation.error_status_code = exc.status_code
        session.commit()
        raise

    try:
        payment_result = await payment.authorize(
            booking_id=booking.id,
            user_id=user_id,
            total_amount=f"{booking.total_amount:.2f}",
            currency=booking.currency,
            payment=payment_selection,
            access_token=access_token,
            idempotency_key=_payment_idempotency_key("authorize", idempotency_key),
            correlation_id=correlation_id,
        )
    except BookingError as exc:
        if catalog_items:
            await _release_reservation(
                catalog, booking.id, reservation_key, correlation_id
            )
        operation.status = OperationStatus.FAILED
        operation.error_code = exc.code
        operation.error_status_code = exc.status_code
        session.commit()
        raise
    except DependencyUnavailable:
        raise

    if payment_result.status not in {"CAPTURED", "AUTHORIZED"}:
        if catalog_items:
            await _release_reservation(
                catalog, booking.id, reservation_key, correlation_id
            )
        operation.status = OperationStatus.FAILED
        operation.error_code = "PAYMENT_FAILED"
        operation.error_status_code = 402
        session.commit()
        raise BookingError("PAYMENT_FAILED", "Payment did not complete.", 402)

    try:
        if catalog_items:
            await catalog.confirm_reservation(
                booking_id=booking.id,
                idempotency_key=reservation_key,
                correlation_id=correlation_id,
            )
        booking.payment_transaction_id = payment_result.transaction_id
        transition_booking(booking, BookingStatus.CONFIRMED)
        operation.status = OperationStatus.SUCCEEDED
        session.commit()
    except SQLAlchemyError, BookingError, DependencyUnavailable:
        session.rollback()
        await payment.refund(
            transaction_id=payment_result.transaction_id,
            access_token=access_token,
            idempotency_key=_payment_idempotency_key(
                "compensate", str(booking.id) + idempotency_key
            ),
            correlation_id=correlation_id,
        )
        if catalog_items:
            await _release_reservation(
                catalog, booking.id, reservation_key, correlation_id
            )
        failed_operation = get_operation(session, idempotency_key)
        if failed_operation is not None:
            failed_operation.status = OperationStatus.FAILED
            failed_operation.error_code = "PAYMENT_FAILED"
            failed_operation.error_status_code = 503
            session.commit()
        raise BookingError(
            "DEPENDENCY_UNAVAILABLE",
            "The booking could not be confirmed; payment compensation was attempted.",
            503,
        ) from None
    return booking, replayed


def update_booking(
    session: Session,
    *,
    booking_id: UUID,
    user_id: UUID,
    travellers: list[TravellerInput] | None,
    contact_email: str | None,
    update_contact_email: bool,
) -> Booking:
    """Update only owner-controlled traveller/contact details on a confirmed trip."""
    booking = get_booking(session, booking_id, lock=True)
    if booking is None:
        raise BookingError("NOT_FOUND", "The booking was not found.", 404)
    if booking.user_id != user_id:
        raise BookingError("ACCESS_DENIED", "Access to this booking is denied.", 403)
    if booking.status != BookingStatus.CONFIRMED:
        raise BookingError(
            "INVALID_BOOKING_STATE", "Only confirmed bookings can be updated.", 409
        )
    if booking.start_date < datetime.now(UTC).date():
        raise BookingError(
            "TRAVEL_DATE_PASSED", "This booking can no longer be edited.", 409
        )
    if datetime.now(UTC) >= _as_utc(booking.cancellation_deadline):
        raise BookingError(
            "CANCELLATION_DEADLINE_PASSED", "The booking update window has closed.", 409
        )
    if travellers is not None:
        if len(travellers) != len(booking.travellers):
            raise BookingError(
                "QUOTE_REQUIRED", "Changing traveller count requires a new quote.", 409
            )
        for current, updated in zip(booking.travellers, travellers, strict=True):
            if current.traveller_type != updated.traveller_type:
                raise BookingError(
                    "QUOTE_REQUIRED",
                    "Changing traveller type requires a new quote.",
                    409,
                )
            current.first_name = updated.first_name
            current.last_name = updated.last_name
            current.date_of_birth = updated.date_of_birth
            current.nationality = updated.nationality
    if update_contact_email:
        booking.contact_email = contact_email
    booking.updated_at = utc_now()
    session.commit()
    session.refresh(booking)
    return booking


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
