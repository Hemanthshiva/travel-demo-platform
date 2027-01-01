"""Queries and writes for Payment Service-owned records."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..db.models import (
    CreditRestoreOperation,
    DemoPaymentCard,
    PaymentCreditAllocation,
    PaymentRefund,
    PaymentStatus,
    PaymentTransaction,
    PromotionalCredit,
    PromotionalCreditStatus,
)


def list_demo_cards(session: Session, user_id: UUID) -> list[DemoPaymentCard]:
    """Return active fictional cards for one owner."""
    now = datetime.now(UTC)
    return list(
        session.scalars(
            select(DemoPaymentCard)
            .where(
                DemoPaymentCard.user_id == user_id,
                DemoPaymentCard.is_active.is_(True),
                or_(
                    DemoPaymentCard.expiry_year > now.year,
                    and_(
                        DemoPaymentCard.expiry_year == now.year,
                        DemoPaymentCard.expiry_month >= now.month,
                    ),
                ),
            )
            .order_by(DemoPaymentCard.brand, DemoPaymentCard.card_key)
        ).all()
    )


def get_demo_card(
    session: Session, card_id: UUID, *, lock: bool = False
) -> DemoPaymentCard | None:
    """Find a saved demo card by ID, optionally locking it for authorization."""
    now = datetime.now(UTC)
    statement = select(DemoPaymentCard).where(
        DemoPaymentCard.id == card_id,
        DemoPaymentCard.is_active.is_(True),
        or_(
            DemoPaymentCard.expiry_year > now.year,
            and_(
                DemoPaymentCard.expiry_year == now.year,
                DemoPaymentCard.expiry_month >= now.month,
            ),
        ),
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def get_transaction_by_key(
    session: Session, idempotency_key: str
) -> PaymentTransaction | None:
    """Find an authorization by its client idempotency key."""
    return session.scalar(
        select(PaymentTransaction).where(
            PaymentTransaction.idempotency_key == idempotency_key
        )
    )


def get_transaction(
    session: Session, transaction_id: UUID, *, lock: bool = False
) -> PaymentTransaction | None:
    """Find a transaction by its public UUID, optionally locking it."""
    statement = select(PaymentTransaction).where(
        PaymentTransaction.id == transaction_id
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def list_transactions(
    session: Session,
    user_id: UUID,
    *,
    booking_id: UUID | None,
    status: PaymentStatus | None,
    page: int,
    page_size: int,
) -> tuple[list[PaymentTransaction], int]:
    """Return a filtered transaction page belonging to one user."""
    filters = [PaymentTransaction.user_id == user_id]
    if booking_id is not None:
        filters.append(PaymentTransaction.booking_id == booking_id)
    if status is not None:
        filters.append(PaymentTransaction.status == status)
    total = session.scalar(
        select(func.count()).select_from(PaymentTransaction).where(*filters)
    )
    items = list(
        session.scalars(
            select(PaymentTransaction)
            .where(*filters)
            .order_by(PaymentTransaction.created_at.desc(), PaymentTransaction.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return items, total or 0


def list_credits(session: Session, user_id: UUID) -> list[PromotionalCredit]:
    """Return active, unexpired credits for one owner."""
    return list(
        session.scalars(
            select(PromotionalCredit)
            .where(
                PromotionalCredit.user_id == user_id,
                PromotionalCredit.status == PromotionalCreditStatus.ACTIVE,
            )
            .order_by(PromotionalCredit.expires_at, PromotionalCredit.credit_code)
        ).all()
    )


def get_credit_by_id(
    session: Session, credit_id: UUID, *, lock: bool = False
) -> PromotionalCredit | None:
    """Find one credit balance by primary key, optionally locking it."""
    statement = select(PromotionalCredit).where(PromotionalCredit.id == credit_id)
    if lock:
        statement = statement.with_for_update()
    return session.scalar(statement)


def get_allocations(
    session: Session, transaction_id: UUID
) -> list[PaymentCreditAllocation]:
    """Return credit allocations in deterministic lock order."""
    return list(
        session.scalars(
            select(PaymentCreditAllocation)
            .where(PaymentCreditAllocation.transaction_id == transaction_id)
            .order_by(PaymentCreditAllocation.promotional_credit_id)
            .with_for_update()
        ).all()
    )


def get_refund_by_key(session: Session, idempotency_key: str) -> PaymentRefund | None:
    """Find a refund operation by its idempotency key."""
    return session.scalar(
        select(PaymentRefund).where(PaymentRefund.idempotency_key == idempotency_key)
    )


def get_refund_by_transaction(
    session: Session, transaction_id: UUID
) -> PaymentRefund | None:
    """Find the one full refund operation for a transaction, if present."""
    return session.scalar(
        select(PaymentRefund).where(PaymentRefund.transaction_id == transaction_id)
    )


def get_credit_restore_by_key(
    session: Session, idempotency_key: str
) -> CreditRestoreOperation | None:
    """Find a credit restoration by its idempotency key."""
    return session.scalar(
        select(CreditRestoreOperation).where(
            CreditRestoreOperation.idempotency_key == idempotency_key
        )
    )
