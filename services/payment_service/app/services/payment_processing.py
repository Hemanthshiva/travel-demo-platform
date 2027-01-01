"""Transactional mock authorization, credit allocation, and refund logic."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.config import get_settings
from ..core.idempotency_store import archived_key, expires_at, is_expired
from ..db.models import (
    CardBrand,
    CreditRestoreOperation,
    DemoPaymentCard,
    PaymentCreditAllocation,
    PaymentRefund,
    PaymentStatus,
    PaymentTransaction,
    PromotionalCredit,
    PromotionalCreditStatus,
    utc_now,
)
from ..repositories.payment_repo import (
    get_allocations,
    get_credit_by_id,
    get_credit_restore_by_key,
    get_demo_card,
    get_refund_by_key,
    get_refund_by_transaction,
    get_transaction,
    get_transaction_by_key,
    list_demo_cards,
)
from ..repositories.payment_repo import (
    list_credits as repository_list_credits,
)
from ..repositories.payment_repo import (
    list_transactions as repository_list_transactions,
)
from ..schemas.payment import (
    CreditApplyRequest,
    CreditApplyResponse,
    CreditRestoreRequest,
    PaymentAuthorizationRequest,
    PaymentQuoteRequest,
    PaymentQuoteResponse,
)


class PaymentOperationError(Exception):
    """Safe domain failure mapped to the documented API error format."""

    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _fingerprint_authorization(payload: PaymentAuthorizationRequest) -> str:
    """Hash canonical authorization values, including nested method selection."""
    normalized = {
        "booking_id": str(payload.booking_id),
        "user_id": str(payload.user_id),
        "total_amount": format(payload.total_amount.quantize(Decimal("0.01")), ".2f"),
        "currency": payload.currency,
        "payment_method": {
            "type": payload.payment_method.type.value,
            "demo_card_id": (
                str(payload.payment_method.demo_card_id)
                if payload.payment_method.demo_card_id is not None
                else None
            ),
            "mock_payment_token": payload.mock_payment_token,
            "promotional_credit_amount": format(
                payload.promotional_credit_amount.quantize(Decimal("0.01")), ".2f"
            ),
        },
    }
    serialized = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode()).hexdigest()


def _credit_fingerprint(request: CreditRestoreRequest) -> str:
    """Hash a restoration target and normalized amount."""
    normalized = (
        f"{request.transaction_id}:{request.amount.quantize(Decimal('0.01')):.2f}"
    )
    return hashlib.sha256(normalized.encode()).hexdigest()


def _as_utc(value: datetime) -> datetime:
    """Normalize a database timestamp returned without timezone metadata."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _credit_balances(
    session: Session,
    user_id: UUID,
    currency: str,
    *,
    lock: bool,
) -> tuple[list[PromotionalCredit], Decimal, bool]:
    """Lock and return eligible balances, total, and whether credits have expired."""
    statement = (
        select(PromotionalCredit)
        .where(
            PromotionalCredit.user_id == user_id,
            PromotionalCredit.currency == currency,
        )
        .order_by(PromotionalCredit.id)
    )
    if lock:
        statement = statement.with_for_update()
    records = list(session.scalars(statement).all())
    now = utc_now()
    eligible: list[PromotionalCredit] = []
    has_expired = False
    for credit in records:
        if (
            credit.status == PromotionalCreditStatus.ACTIVE
            and _as_utc(credit.expires_at) > now
            and credit.balance > 0
        ):
            eligible.append(credit)
        elif credit.balance > 0 and (
            credit.status == PromotionalCreditStatus.EXPIRED
            or _as_utc(credit.expires_at) <= now
        ):
            has_expired = True
            if credit.status == PromotionalCreditStatus.ACTIVE:
                credit.status = PromotionalCreditStatus.EXPIRED
    eligible.sort(key=lambda credit: (_as_utc(credit.expires_at), credit.id))
    total = sum((credit.balance for credit in eligible), Decimal("0.00"))
    return eligible, total, has_expired


def _require_available_credit(
    session: Session,
    user_id: UUID,
    currency: str,
    amount: Decimal,
    *,
    lock: bool,
) -> list[PromotionalCredit]:
    """Reject expired or insufficient balances before an operation proceeds."""
    if amount <= 0:
        return []
    credits, available, has_expired = _credit_balances(
        session, user_id, currency, lock=lock
    )
    if available < amount:
        if has_expired:
            raise PaymentOperationError(
                "EXPIRED_CREDIT", "The available promotional credit has expired.", 422
            )
        raise PaymentOperationError(
            "INSUFFICIENT_CREDITS",
            "The promotional credit balance is insufficient.",
            422,
        )
    return credits


def quote_payment(
    session: Session, user_id: UUID, request: PaymentQuoteRequest
) -> PaymentQuoteResponse:
    """Validate credit eligibility and calculate a payment quote."""
    _ = _require_available_credit(
        session,
        user_id,
        request.currency,
        request.promotional_credit_amount,
        lock=False,
    )
    payable = request.total_amount - request.promotional_credit_amount
    return PaymentQuoteResponse(
        subtotal=request.total_amount,
        discount=request.promotional_credit_amount,
        payable=payable,
        currency=request.currency,
        credits_applied=request.promotional_credit_amount,
    )


def apply_credit(
    session: Session, user_id: UUID, request: CreditApplyRequest
) -> CreditApplyResponse:
    """Validate a proposed credit deduction without changing the balance."""
    _ = _require_available_credit(
        session,
        user_id,
        request.currency,
        request.promotional_credit_amount,
        lock=False,
    )
    payable = request.subtotal - request.promotional_credit_amount
    return CreditApplyResponse(
        subtotal=request.subtotal,
        discount=request.promotional_credit_amount,
        payable=payable,
        currency=request.currency,
        credits_applied=request.promotional_credit_amount,
    )


def list_user_credits(session: Session, user_id: UUID) -> list[PromotionalCredit]:
    """Return only currently active and unexpired credit records."""
    now = utc_now()
    return [
        credit
        for credit in repository_list_credits(session, user_id)
        if _as_utc(credit.expires_at) > now and credit.balance > 0
    ]


def list_user_demo_cards(session: Session, user_id: UUID) -> list[DemoPaymentCard]:
    """Return this user's active saved demo cards."""
    return list_demo_cards(session, user_id)


def ensure_user_demo_cards(session: Session, user_id: UUID) -> list[DemoPaymentCard]:
    """Create the fictional card profiles missing for one authenticated user."""
    now = datetime.now(UTC)
    definitions = (
        ("visa-primary", CardBrand.VISA, "4242"),
        ("visa-secondary", CardBrand.VISA, "1881"),
        ("mastercard-primary", CardBrand.MASTERCARD, "5100"),
        ("mastercard-secondary", CardBrand.MASTERCARD, "0005"),
        ("amex-primary", CardBrand.AMEX, "0005"),
        ("amex-secondary", CardBrand.AMEX, "0009"),
    )
    existing_keys = set(
        session.scalars(
            select(DemoPaymentCard.card_key).where(
                DemoPaymentCard.user_id == user_id
            )
        ).all()
    )
    for card_key, brand, last_four in definitions:
        if card_key not in existing_keys:
            session.add(
                DemoPaymentCard(
                    user_id=user_id,
                    card_key=card_key,
                    cardholder_name="DEMO CUSTOMER",
                    brand=brand,
                    last_four=last_four,
                    expiry_month=12,
                    expiry_year=now.year + 3,
                )
            )
    session.flush()
    return list_user_demo_cards(session, user_id)


def list_user_transactions(
    session: Session,
    user_id: UUID,
    *,
    booking_id: UUID | None,
    status: PaymentStatus | None,
    page: int,
    page_size: int,
) -> tuple[list[PaymentTransaction], int]:
    """Return the authenticated user's filtered transaction collection."""
    return repository_list_transactions(
        session,
        user_id,
        booking_id=booking_id,
        status=status,
        page=page,
        page_size=page_size,
    )


def _check_authorization_replay(
    transaction: PaymentTransaction,
    user_id: UUID,
    fingerprint: str,
) -> None:
    if transaction.user_id != user_id or transaction.request_fingerprint != fingerprint:
        raise PaymentOperationError(
            "IDEMPOTENCY_CONFLICT",
            "The idempotency key was already used with a different request.",
            409,
        )


def authorize_payment(
    session: Session,
    user_id: UUID,
    idempotency_key: str,
    request: PaymentAuthorizationRequest,
) -> tuple[PaymentTransaction, bool]:
    """Persist one deterministic mock attempt and atomically debit credits."""
    if request.user_id != user_id:
        raise PaymentOperationError(
            "ACCESS_DENIED",
            "The payment user does not match the authenticated user.",
            403,
        )
    fingerprint = _fingerprint_authorization(request)
    existing = get_transaction_by_key(session, idempotency_key)
    now = utc_now()
    if existing is not None:
        if not is_expired(existing.idempotency_expires_at, now):
            _check_authorization_replay(existing, user_id, fingerprint)
            return existing, True
        existing.idempotency_key = archived_key(existing.id)
        session.flush()

    payment_method = request.payment_method
    demo_card: DemoPaymentCard | None = None
    if payment_method.demo_card_id is not None:
        demo_card = get_demo_card(session, payment_method.demo_card_id, lock=True)
        if demo_card is None or demo_card.user_id != user_id:
            raise PaymentOperationError(
                "INVALID_PAYMENT_METHOD",
                "The saved demo card is unavailable.",
                422,
            )
    token = request.mock_payment_token
    credits = _require_available_credit(
        session,
        user_id,
        request.currency,
        request.promotional_credit_amount,
        lock=True,
    )
    status_by_token = {
        "mock_success_token": PaymentStatus.CAPTURED,
        "mock_declined_token": PaymentStatus.DECLINED,
        "mock_failed_token": PaymentStatus.FAILED,
        "mock_timeout_token": PaymentStatus.FAILED,
        None: PaymentStatus.CAPTURED,
    }
    outcome = status_by_token[token]
    transaction = PaymentTransaction(
        id=uuid4(),
        demo_card_id=demo_card.id if demo_card is not None else None,
        booking_id=request.booking_id,
        user_id=user_id,
        provider="MOCK",
        payment_method_type=payment_method.type,
        mock_payment_token=token,
        amount=request.total_amount,
        currency=request.currency,
        status=outcome,
        transaction_reference=f"MOCK-{uuid4().hex[:16].upper()}",
        idempotency_key=idempotency_key,
        idempotency_expires_at=expires_at(now, get_settings().idempotency_ttl_hours),
        request_fingerprint=fingerprint,
    )
    session.add(transaction)
    session.flush()
    if outcome == PaymentStatus.CAPTURED and request.promotional_credit_amount > 0:
        _deduct_credits(
            session, transaction, credits, request.promotional_credit_amount
        )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = get_transaction_by_key(session, idempotency_key)
        if existing is not None and not is_expired(
            existing.idempotency_expires_at, utc_now()
        ):
            _check_authorization_replay(existing, user_id, fingerprint)
            return existing, True
        raise PaymentOperationError(
            "CONFLICT", "The payment could not be recorded.", 409
        ) from None
    session.refresh(transaction)
    return transaction, False


def _deduct_credits(
    session: Session,
    transaction: PaymentTransaction,
    credits: list[PromotionalCredit],
    amount: Decimal,
) -> None:
    """Spend active credits in expiry order in the authorization transaction."""
    remaining = amount
    for credit in credits:
        if remaining <= 0:
            break
        portion = min(credit.balance, remaining)
        credit.balance -= portion
        if credit.balance == 0:
            credit.status = PromotionalCreditStatus.USED_UP
        session.add(
            PaymentCreditAllocation(
                transaction_id=transaction.id,
                promotional_credit_id=credit.id,
                amount=portion,
            )
        )
        remaining -= portion
    if remaining > 0:
        raise PaymentOperationError(
            "INSUFFICIENT_CREDITS",
            "The promotional credit balance changed before authorization.",
            409,
        )


def _check_operation_replay(
    *,
    user_id: UUID,
    stored_user_id: UUID,
    stored_fingerprint: str,
    fingerprint: str,
) -> None:
    if stored_user_id != user_id or stored_fingerprint != fingerprint:
        raise PaymentOperationError(
            "IDEMPOTENCY_CONFLICT",
            "The idempotency key was already used with a different request.",
            409,
        )


def _restore_allocations(
    session: Session,
    transaction_id: UUID,
    amount: Decimal,
    *,
    require_full: bool,
) -> None:
    """Restore up to the remaining recorded credit allocation amounts."""
    allocations = get_allocations(session, transaction_id)
    available = sum(
        (allocation.amount - allocation.restored_amount for allocation in allocations),
        Decimal("0.00"),
    )
    if amount > available:
        raise PaymentOperationError(
            "INSUFFICIENT_CREDITS",
            "The requested restoration exceeds the un-restored credit amount.",
            409,
        )
    if require_full and amount != available:
        raise PaymentOperationError(
            "INTERNAL_ERROR", "The full promotional credit could not be restored.", 500
        )
    remaining = amount
    now = utc_now()
    for allocation in allocations:
        if remaining <= 0:
            break
        portion = min(allocation.amount - allocation.restored_amount, remaining)
        if portion <= 0:
            continue
        credit = get_credit_by_id(session, allocation.promotional_credit_id, lock=True)
        if credit is None:
            continue
        credit.balance += portion
        credit.status = (
            PromotionalCreditStatus.EXPIRED
            if _as_utc(credit.expires_at) <= now
            else PromotionalCreditStatus.ACTIVE
        )
        allocation.restored_amount += portion
        if allocation.restored_amount == allocation.amount:
            allocation.restored_at = now
        remaining -= portion
    if remaining > 0:
        raise PaymentOperationError(
            "INSUFFICIENT_CREDITS",
            "The promotional credit balance could not be restored.",
            409,
        )


def refund_payment(
    session: Session,
    user_id: UUID,
    transaction_id: UUID,
    idempotency_key: str,
) -> tuple[PaymentTransaction, bool]:
    """Full-refund an authorized/captured payment and restore remaining credits."""
    transaction = get_transaction(session, transaction_id, lock=True)
    if transaction is None:
        raise PaymentOperationError("NOT_FOUND", "The payment was not found.", 404)
    if transaction.user_id != user_id:
        raise PaymentOperationError(
            "ACCESS_DENIED", "Access to this payment is denied.", 403
        )
    fingerprint = hashlib.sha256(str(transaction_id).encode()).hexdigest()
    previous_refund = get_refund_by_key(session, idempotency_key)
    now = utc_now()
    if previous_refund is not None:
        if not is_expired(previous_refund.idempotency_expires_at, now):
            _check_operation_replay(
                user_id=user_id,
                stored_user_id=transaction.user_id,
                stored_fingerprint=previous_refund.request_fingerprint,
                fingerprint=fingerprint,
            )
            return transaction, True
        previous_refund.idempotency_key = archived_key(previous_refund.id)
        session.flush()
    if get_refund_by_transaction(session, transaction_id) is not None:
        raise PaymentOperationError(
            "IDEMPOTENCY_CONFLICT", "This payment has already been refunded.", 409
        )
    if transaction.status not in {PaymentStatus.AUTHORIZED, PaymentStatus.CAPTURED}:
        raise PaymentOperationError(
            "PAYMENT_FAILED",
            "Only authorized or captured payments can be refunded.",
            409,
        )

    allocations = get_allocations(session, transaction.id)
    remaining_credit = sum(
        (allocation.amount - allocation.restored_amount for allocation in allocations),
        Decimal("0.00"),
    )
    refund = PaymentRefund(
        transaction_id=transaction.id,
        idempotency_key=idempotency_key,
        idempotency_expires_at=expires_at(now, get_settings().idempotency_ttl_hours),
        request_fingerprint=fingerprint,
    )
    session.add(refund)
    if remaining_credit > 0:
        _restore_allocations(
            session, transaction.id, remaining_credit, require_full=True
        )
    transaction.status = PaymentStatus.REFUNDED
    transaction.updated_at = now
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        previous_refund = get_refund_by_key(session, idempotency_key)
        if previous_refund is not None and not is_expired(
            previous_refund.idempotency_expires_at, utc_now()
        ):
            previous_transaction = get_transaction(
                session, previous_refund.transaction_id
            )
            if previous_transaction is not None:
                _check_operation_replay(
                    user_id=user_id,
                    stored_user_id=previous_transaction.user_id,
                    stored_fingerprint=previous_refund.request_fingerprint,
                    fingerprint=fingerprint,
                )
                return previous_transaction, True
        raise PaymentOperationError(
            "IDEMPOTENCY_CONFLICT", "The payment could not be refunded.", 409
        ) from None
    session.refresh(transaction)
    return transaction, False


def restore_credits(
    session: Session,
    user_id: UUID,
    request: CreditRestoreRequest,
    idempotency_key: str,
) -> tuple[CreditRestoreOperation, bool]:
    """Idempotently restore a bounded amount previously deducted for a payment."""
    fingerprint = _credit_fingerprint(request)
    existing = get_credit_restore_by_key(session, idempotency_key)
    now = utc_now()
    if existing is not None:
        if not is_expired(existing.idempotency_expires_at, now):
            _check_operation_replay(
                user_id=user_id,
                stored_user_id=existing.user_id,
                stored_fingerprint=existing.request_fingerprint,
                fingerprint=fingerprint,
            )
            return existing, True
        existing.idempotency_key = archived_key(existing.id)
        session.flush()

    transaction = get_transaction(session, request.transaction_id, lock=True)
    if transaction is None:
        raise PaymentOperationError("NOT_FOUND", "The payment was not found.", 404)
    if transaction.user_id != user_id:
        raise PaymentOperationError(
            "ACCESS_DENIED", "Access to this payment is denied.", 403
        )
    if transaction.status not in {PaymentStatus.AUTHORIZED, PaymentStatus.CAPTURED}:
        raise PaymentOperationError(
            "PAYMENT_FAILED", "Credit cannot be restored for this payment state.", 409
        )
    _restore_allocations(session, transaction.id, request.amount, require_full=False)
    operation = CreditRestoreOperation(
        transaction_id=transaction.id,
        user_id=user_id,
        amount=request.amount,
        idempotency_key=idempotency_key,
        idempotency_expires_at=expires_at(now, get_settings().idempotency_ttl_hours),
        request_fingerprint=fingerprint,
    )
    session.add(operation)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = get_credit_restore_by_key(session, idempotency_key)
        if existing is not None and not is_expired(
            existing.idempotency_expires_at, utc_now()
        ):
            _check_operation_replay(
                user_id=user_id,
                stored_user_id=existing.user_id,
                stored_fingerprint=existing.request_fingerprint,
                fingerprint=fingerprint,
            )
            return existing, True
        raise PaymentOperationError(
            "IDEMPOTENCY_CONFLICT", "The credit restoration could not be recorded.", 409
        ) from None
    session.refresh(operation)
    return operation, False
