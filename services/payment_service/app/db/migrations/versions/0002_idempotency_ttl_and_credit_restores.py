"""Add idempotency expiration and partial credit restoration audit.

Revision ID: 0002_idempotency_ttl
Revises: 0001_payment_transactions
Create Date: 2026-10-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_idempotency_ttl"
down_revision: str | Sequence[str] | None = "0001_payment_transactions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Persist key expiry and bounded credit-restoration operations."""
    op.add_column(
        "payment_transaction",
        sa.Column("idempotency_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "payment_refund",
        sa.Column("idempotency_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "payment_credit_allocation",
        sa.Column(
            "restored_amount",
            sa.Numeric(precision=12, scale=2),
            server_default="0.00",
            nullable=False,
        ),
    )
    with op.batch_alter_table("payment_credit_allocation") as batch_op:
        batch_op.create_check_constraint(
            "ck_payment_credit_allocation_restored_bounds",
            "restored_amount >= 0 AND restored_amount <= amount",
        )
    op.create_table(
        "credit_restore_operation",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("transaction_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("idempotency_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_credit_restore_operation_positive"),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["payment_transaction.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_credit_restore_operation_idempotency_key",
        "credit_restore_operation",
        ["idempotency_key"],
        unique=True,
    )


def downgrade() -> None:
    """Remove partial restore/idempotency-expiry additions."""
    op.drop_index(
        "uq_credit_restore_operation_idempotency_key",
        table_name="credit_restore_operation",
    )
    op.drop_table("credit_restore_operation")
    with op.batch_alter_table("payment_credit_allocation") as batch_op:
        batch_op.drop_constraint(
            "ck_payment_credit_allocation_restored_bounds", type_="check"
        )
        batch_op.drop_column("restored_amount")
    op.drop_column("payment_refund", "idempotency_expires_at")
    op.drop_column("payment_transaction", "idempotency_expires_at")
