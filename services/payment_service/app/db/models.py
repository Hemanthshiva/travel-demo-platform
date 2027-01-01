"""SQLAlchemy models owned by the Payment Service."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Table,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    """Return the current timezone-aware UTC time."""
    return datetime.now(UTC)


def _enum_values[E: StrEnum](values: type[E]) -> list[str]:
    return [value.value for value in values]


class Base(DeclarativeBase):
    """Base metadata for Payment Service tables."""


# User ownership is enforced by Auth's shared users table, not a Payment model.
Table("users", Base.metadata, Column("id", Uuid(as_uuid=True), primary_key=True))


class PaymentMethodType(StrEnum):
    """Supported mock payment sources."""

    MOCK_CARD = "MOCK_CARD"
    PROMO_CREDIT = "PROMO_CREDIT"
    COMBINED = "COMBINED"


class CardBrand(StrEnum):
    """Supported card networks for fictional saved demo cards."""

    VISA = "VISA"
    MASTERCARD = "MASTERCARD"
    AMEX = "AMEX"


class PaymentStatus(StrEnum):
    """Lifecycle status of a mock payment transaction."""

    AUTHORIZED = "AUTHORIZED"
    CAPTURED = "CAPTURED"
    FAILED = "FAILED"
    DECLINED = "DECLINED"
    REFUNDED = "REFUNDED"


class PromotionalCreditStatus(StrEnum):
    """Availability status of a promotional credit balance."""

    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    USED_UP = "USED_UP"


class PaymentTransaction(Base):
    """A mock payment attempt; the mock token is never exposed to API clients."""

    __tablename__: str = "payment_transaction"
    __table_args__: tuple[object, ...] = (
        Index("ix_payment_transaction_booking_id", "booking_id"),
        Index(
            "uq_payment_transaction_idempotency_key",
            "idempotency_key",
            unique=True,
        ),
        CheckConstraint(
            "amount >= 0", name="ck_payment_transaction_amount_nonnegative"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    demo_card_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "demo_payment_card.id",
            ondelete="SET NULL",
            name="fk_payment_transaction_demo_card_id_demo_payment_card",
        ),
        nullable=True,
    )
    booking_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(16), nullable=False, default="MOCK")
    payment_method_type: Mapped[PaymentMethodType] = mapped_column(
        Enum(
            PaymentMethodType,
            name="payment_method_type",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    mock_payment_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="GBP")
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(
            PaymentStatus,
            name="payment_status",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    transaction_reference: Mapped[str] = mapped_column(
        String(40), nullable=False, unique=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class DemoPaymentCard(Base):
    """A safe, fictional saved card profile; no PAN or CVV is stored."""

    __tablename__: str = "demo_payment_card"
    __table_args__: tuple[object, ...] = (
        Index(
            "uq_demo_payment_card_user_id_card_key",
            "user_id",
            "card_key",
            unique=True,
        ),
        CheckConstraint(
            "expiry_month BETWEEN 1 AND 12", name="ck_demo_payment_card_expiry_month"
        ),
        CheckConstraint("expiry_year >= 2000", name="ck_demo_payment_card_expiry_year"),
        CheckConstraint("length(last_four) = 4", name="ck_demo_payment_card_last_four"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    card_key: Mapped[str] = mapped_column(String(40), nullable=False)
    cardholder_name: Mapped[str] = mapped_column(String(100), nullable=False)
    brand: Mapped[CardBrand] = mapped_column(
        Enum(
            CardBrand,
            name="demo_card_brand",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    last_four: Mapped[str] = mapped_column(String(4), nullable=False)
    expiry_month: Mapped[int] = mapped_column(nullable=False)
    expiry_year: Mapped[int] = mapped_column(nullable=False)
    is_active: Mapped[bool] = mapped_column(nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class PromotionalCredit(Base):
    """Spendable, user-owned promotional balance."""

    __tablename__: str = "promotional_credit"
    __table_args__: tuple[object, ...] = (
        Index("ix_promotional_credit_user_id_status", "user_id", "status"),
        Index(
            "uq_promotional_credit_user_id_code", "user_id", "credit_code", unique=True
        ),
        CheckConstraint(
            "balance >= 0", name="ck_promotional_credit_balance_nonnegative"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    credit_code: Mapped[str] = mapped_column(String(40), nullable=False)
    balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    status: Mapped[PromotionalCreditStatus] = mapped_column(
        Enum(
            PromotionalCreditStatus,
            name="promotional_credit_status",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=PromotionalCreditStatus.ACTIVE,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class PaymentCreditAllocation(Base):
    """Audit which credit balances funded a transaction for safe refunds."""

    __tablename__: str = "payment_credit_allocation"
    __table_args__: tuple[object, ...] = (
        CheckConstraint("amount > 0", name="ck_payment_credit_allocation_positive"),
        CheckConstraint(
            "restored_amount >= 0 AND restored_amount <= amount",
            name="ck_payment_credit_allocation_restored_bounds",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    transaction_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_transaction.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    promotional_credit_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("promotional_credit.id", ondelete="RESTRICT"),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    restored_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00"), server_default="0.00"
    )
    restored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PaymentRefund(Base):
    """Durable idempotency and audit record for a full mock refund."""

    __tablename__: str = "payment_refund"
    __table_args__: tuple[object, ...] = (
        Index("uq_payment_refund_idempotency_key", "idempotency_key", unique=True),
        Index("uq_payment_refund_transaction_id", "transaction_id", unique=True),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    transaction_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_transaction.id", ondelete="CASCADE"),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class CreditRestoreOperation(Base):
    """Idempotency record for partial promotional credit restorations."""

    __tablename__: str = "credit_restore_operation"
    __table_args__: tuple[object, ...] = (
        Index(
            "uq_credit_restore_operation_idempotency_key",
            "idempotency_key",
            unique=True,
        ),
        CheckConstraint("amount > 0", name="ck_credit_restore_operation_positive"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    transaction_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_transaction.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
