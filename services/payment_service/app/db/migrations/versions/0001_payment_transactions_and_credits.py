"""Create mock payment transactions and promotional credit tables.

Revision ID: 0001_payment_transactions
Revises:
Create Date: 2026-10-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_payment_transactions"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create Payment Service-owned records and supporting audit tables."""
    op.create_table(
        "payment_transaction",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("booking_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("payment_method_type", sa.String(length=12), nullable=False),
        sa.Column("mock_payment_token", sa.String(length=64), nullable=True),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("transaction_reference", sa.String(length=40), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "amount >= 0", name="ck_payment_transaction_amount_nonnegative"
        ),
        sa.CheckConstraint(
            "payment_method_type IN ('MOCK_CARD', 'PROMO_CREDIT', 'COMBINED')",
            name="payment_method_type",
        ),
        sa.CheckConstraint(
            "status IN ('AUTHORIZED', 'CAPTURED', 'FAILED', 'DECLINED', 'REFUNDED')",
            name="payment_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("transaction_reference"),
    )
    op.create_index(
        "ix_payment_transaction_booking_id", "payment_transaction", ["booking_id"]
    )
    op.create_index(
        "ix_payment_transaction_user_id", "payment_transaction", ["user_id"]
    )
    op.create_index(
        "uq_payment_transaction_idempotency_key",
        "payment_transaction",
        ["idempotency_key"],
        unique=True,
    )

    op.create_table(
        "promotional_credit",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("credit_code", sa.String(length=40), nullable=False),
        sa.Column("balance", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "balance >= 0", name="ck_promotional_credit_balance_nonnegative"
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'EXPIRED', 'USED_UP')",
            name="promotional_credit_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_promotional_credit_user_id_status",
        "promotional_credit",
        ["user_id", "status"],
    )
    op.create_index(
        "uq_promotional_credit_user_id_code",
        "promotional_credit",
        ["user_id", "credit_code"],
        unique=True,
    )

    op.create_table(
        "payment_credit_allocation",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transaction_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("promotional_credit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("restored_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_payment_credit_allocation_positive"),
        sa.ForeignKeyConstraint(
            ["promotional_credit_id"], ["promotional_credit.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["payment_transaction.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_payment_credit_allocation_transaction_id",
        "payment_credit_allocation",
        ["transaction_id"],
    )

    op.create_table(
        "payment_refund",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transaction_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["payment_transaction.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_payment_refund_idempotency_key",
        "payment_refund",
        ["idempotency_key"],
        unique=True,
    )
    op.create_index(
        "uq_payment_refund_transaction_id",
        "payment_refund",
        ["transaction_id"],
        unique=True,
    )


def downgrade() -> None:
    """Drop owned tables in foreign-key-safe order."""
    op.drop_index("uq_payment_refund_transaction_id", table_name="payment_refund")
    op.drop_index("uq_payment_refund_idempotency_key", table_name="payment_refund")
    op.drop_table("payment_refund")
    op.drop_index(
        "ix_payment_credit_allocation_transaction_id",
        table_name="payment_credit_allocation",
    )
    op.drop_table("payment_credit_allocation")
    op.drop_index("uq_promotional_credit_user_id_code", table_name="promotional_credit")
    op.drop_index(
        "ix_promotional_credit_user_id_status", table_name="promotional_credit"
    )
    op.drop_table("promotional_credit")
    op.drop_index(
        "uq_payment_transaction_idempotency_key", table_name="payment_transaction"
    )
    op.drop_index("ix_payment_transaction_user_id", table_name="payment_transaction")
    op.drop_index("ix_payment_transaction_booking_id", table_name="payment_transaction")
    op.drop_table("payment_transaction")
