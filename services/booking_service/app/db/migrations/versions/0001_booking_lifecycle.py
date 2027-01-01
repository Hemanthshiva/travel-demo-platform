"""Create Booking quotes, bookings, line items, travellers, and operations.

Revision ID: 0001_booking_lifecycle
Revises:
Create Date: 2026-10-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_booking_lifecycle"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True)


def upgrade() -> None:
    """Create the Booking Service's own durable lifecycle tables."""
    op.create_table(
        "booking_quote",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "booking_type",
            _enum("booking_type", ("FLIGHT", "HOTEL", "HOLIDAY", "COMBINED")),
            nullable=False,
        ),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("subtotal", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("discount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("item_snapshots", sa.JSON(), nullable=False),
        sa.Column("traveller_snapshots", sa.JSON(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "subtotal >= 0", name="ck_booking_quote_subtotal_nonnegative"
        ),
        sa.CheckConstraint(
            "discount >= 0", name="ck_booking_quote_discount_nonnegative"
        ),
        sa.CheckConstraint("total >= 0", name="ck_booking_quote_total_nonnegative"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_booking_quote_user_id_created_at",
        "booking_quote",
        ["user_id", "created_at"],
    )
    op.create_index("ix_booking_quote_expires_at", "booking_quote", ["expires_at"])

    op.create_table(
        "booking",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quote_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("booking_reference", sa.String(length=10), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "booking_type",
            _enum("booking_type", ("FLIGHT", "HOTEL", "HOLIDAY", "COMBINED")),
            nullable=False,
        ),
        sa.Column(
            "status",
            _enum(
                "booking_status",
                ("PENDING", "CONFIRMED", "CANCELLED", "FAILED", "COMPLETED"),
            ),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("total_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "promotional_credit_amount",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column("payment_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("cancellation_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payment_transaction_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("contact_email", sa.String(length=254), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("total_amount >= 0", name="ck_booking_total_nonnegative"),
        sa.CheckConstraint(
            "promotional_credit_amount >= 0", name="ck_booking_credit_nonnegative"
        ),
        sa.CheckConstraint(
            "payment_amount >= 0", name="ck_booking_payment_nonnegative"
        ),
        sa.ForeignKeyConstraint(
            ["quote_id"], ["booking_quote.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("quote_id"),
    )
    op.create_index(
        "uq_booking_reference", "booking", ["booking_reference"], unique=True
    )
    op.create_index("ix_booking_user_status", "booking", ["user_id", "status"])

    op.create_table(
        "booking_item",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("booking_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "item_type",
            _enum("booking_item_type", ("FLIGHT", "HOTEL", "PACKAGE")),
            nullable=False,
        ),
        sa.Column("source_item_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("item_snapshot", sa.JSON(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("total_price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.CheckConstraint("quantity >= 1", name="ck_booking_item_quantity_positive"),
        sa.CheckConstraint(
            "unit_price >= 0", name="ck_booking_item_unit_price_nonnegative"
        ),
        sa.CheckConstraint(
            "total_price >= 0", name="ck_booking_item_total_price_nonnegative"
        ),
        sa.ForeignKeyConstraint(["booking_id"], ["booking.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_booking_item_booking_id", "booking_item", ["booking_id"])

    op.create_table(
        "traveller",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("booking_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("first_name", sa.String(length=100), nullable=False),
        sa.Column("last_name", sa.String(length=100), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("nationality", sa.String(length=3), nullable=True),
        sa.Column(
            "traveller_type",
            _enum("traveller_type", ("ADULT", "CHILD", "INFANT")),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["booking_id"], ["booking.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_traveller_booking_id", "traveller", ["booking_id"])

    op.create_table(
        "booking_operation",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("booking_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "operation_type",
            _enum("booking_operation_type", ("CREATE", "CANCEL")),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            _enum("booking_operation_status", ("PENDING", "SUCCEEDED", "FAILED")),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_status_code", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["booking_id"], ["booking.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_booking_operation_idempotency_key",
        "booking_operation",
        ["idempotency_key"],
        unique=True,
    )


def downgrade() -> None:
    """Remove Booking Service lifecycle tables."""
    op.drop_index(
        "uq_booking_operation_idempotency_key", table_name="booking_operation"
    )
    op.drop_table("booking_operation")
    op.drop_index("ix_traveller_booking_id", table_name="traveller")
    op.drop_table("traveller")
    op.drop_index("ix_booking_item_booking_id", table_name="booking_item")
    op.drop_table("booking_item")
    op.drop_index("ix_booking_user_status", table_name="booking")
    op.drop_index("uq_booking_reference", table_name="booking")
    op.drop_table("booking")
    op.drop_index("ix_booking_quote_expires_at", table_name="booking_quote")
    op.drop_index("ix_booking_quote_user_id_created_at", table_name="booking_quote")
    op.drop_table("booking_quote")
