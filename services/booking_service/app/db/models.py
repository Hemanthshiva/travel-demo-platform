"""SQLAlchemy models owned by Booking Service."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(UTC)


def _enum_values[E: StrEnum](values: type[E]) -> list[str]:
    return [value.value for value in values]


class Base(DeclarativeBase):
    """Base metadata for Booking-owned tables."""


class BookingType(StrEnum):
    """Supported purchase compositions."""

    FLIGHT = "FLIGHT"
    HOTEL = "HOTEL"
    HOLIDAY = "HOLIDAY"
    COMBINED = "COMBINED"


class BookingStatus(StrEnum):
    """Booking lifecycle states."""

    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    COMPLETED = "COMPLETED"


class BookingItemType(StrEnum):
    """Catalog inventory represented on a booking."""

    FLIGHT = "FLIGHT"
    HOTEL = "HOTEL"
    PACKAGE = "PACKAGE"


class TravellerType(StrEnum):
    """Passenger category used for inventory/capacity validation."""

    ADULT = "ADULT"
    CHILD = "CHILD"
    INFANT = "INFANT"


class OperationType(StrEnum):
    """Idempotent externally initiated booking operations."""

    CREATE = "CREATE"
    CANCEL = "CANCEL"
    PAYMENT = "PAYMENT"


class OperationStatus(StrEnum):
    """Progress of a cross-service booking operation."""

    PENDING = "PENDING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class BookingQuote(Base):
    """A short-lived user-owned quote with Catalog snapshots."""

    __tablename__: str = "booking_quote"
    __table_args__: tuple[object, ...] = (
        Index("ix_booking_quote_user_id_created_at", "user_id", "created_at"),
        Index("ix_booking_quote_expires_at", "expires_at"),
        CheckConstraint("subtotal >= 0", name="ck_booking_quote_subtotal_nonnegative"),
        CheckConstraint("discount >= 0", name="ck_booking_quote_discount_nonnegative"),
        CheckConstraint("total >= 0", name="ck_booking_quote_total_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    booking_type: Mapped[BookingType] = mapped_column(
        Enum(
            BookingType,
            name="booking_type",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)
    item_snapshots: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, nullable=False
    )
    traveller_snapshots: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class Booking(Base):
    """A confirmed or failed booking and its current lifecycle state."""

    __tablename__: str = "booking"
    __table_args__: tuple[object, ...] = (
        Index("uq_booking_reference", "booking_reference", unique=True),
        Index("ix_booking_user_status", "user_id", "status"),
        CheckConstraint("total_amount >= 0", name="ck_booking_total_nonnegative"),
        CheckConstraint(
            "promotional_credit_amount >= 0",
            name="ck_booking_credit_nonnegative",
        ),
        CheckConstraint("payment_amount >= 0", name="ck_booking_payment_nonnegative"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    quote_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("booking_quote.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    booking_reference: Mapped[str] = mapped_column(String(18), nullable=False)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    booking_type: Mapped[BookingType] = mapped_column(
        Enum(
            BookingType,
            name="booking_type",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    status: Mapped[BookingStatus] = mapped_column(
        Enum(
            BookingStatus,
            name="booking_status",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=BookingStatus.PENDING,
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    promotional_credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    payment_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    cancellation_deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    payment_transaction_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True))
    contact_email: Mapped[str | None] = mapped_column(String(254))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    items: Mapped[list[BookingItem]] = relationship(
        back_populates="booking", cascade="all, delete-orphan", passive_deletes=True
    )
    travellers: Mapped[list[Traveller]] = relationship(
        back_populates="booking", cascade="all, delete-orphan", passive_deletes=True
    )
    operations: Mapped[list[BookingOperation]] = relationship(
        back_populates="booking", cascade="all, delete-orphan", passive_deletes=True
    )


class BookingItem(Base):
    """Frozen Catalog item and price as accepted at quote time."""

    __tablename__: str = "booking_item"
    __table_args__: tuple[object, ...] = (
        Index("ix_booking_item_booking_id", "booking_id"),
        CheckConstraint("quantity >= 1", name="ck_booking_item_quantity_positive"),
        CheckConstraint(
            "unit_price >= 0", name="ck_booking_item_unit_price_nonnegative"
        ),
        CheckConstraint(
            "total_price >= 0", name="ck_booking_item_total_price_nonnegative"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    booking_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("booking.id", ondelete="CASCADE"), nullable=False
    )
    item_type: Mapped[BookingItemType] = mapped_column(
        Enum(
            BookingItemType,
            name="booking_item_type",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    source_item_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    item_snapshot: Mapped[dict[str, object]] = mapped_column(JSON, nullable=False)
    quantity: Mapped[int] = mapped_column(nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    total_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    booking: Mapped[Booking] = relationship(back_populates="items")


class Traveller(Base):
    """A traveller attached to one booking."""

    __tablename__: str = "traveller"
    __table_args__: tuple[object, ...] = (
        Index("ix_traveller_booking_id", "booking_id"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    booking_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("booking.id", ondelete="CASCADE"), nullable=False
    )
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    nationality: Mapped[str | None] = mapped_column(String(3))
    traveller_type: Mapped[TravellerType] = mapped_column(
        Enum(
            TravellerType,
            name="traveller_type",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    booking: Mapped[Booking] = relationship(back_populates="travellers")


class BookingOperation(Base):
    """Durable idempotency and recovery state for create/cancel operations."""

    __tablename__: str = "booking_operation"
    __table_args__: tuple[object, ...] = (
        Index("uq_booking_operation_idempotency_key", "idempotency_key", unique=True),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    booking_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("booking.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    operation_type: Mapped[OperationType] = mapped_column(
        Enum(
            OperationType,
            name="booking_operation_type",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[OperationStatus] = mapped_column(
        Enum(
            OperationStatus,
            name="booking_operation_status",
            native_enum=False,
            create_constraint=True,
            values_callable=_enum_values,
        ),
        nullable=False,
        default=OperationStatus.PENDING,
    )
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_status_code: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    booking: Mapped[Booking] = relationship(back_populates="operations")
