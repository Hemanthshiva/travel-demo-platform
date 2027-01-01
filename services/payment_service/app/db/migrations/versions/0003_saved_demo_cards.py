"""Add safe saved demo payment cards.

Revision ID: 0003_saved_demo_cards
Revises: 0002_idempotency_ttl
Create Date: 2026-10-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_saved_demo_cards"
down_revision: str | Sequence[str] | None = "0002_idempotency_ttl"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Persist per-user card display metadata without payment credentials."""
    op.create_table(
        "demo_payment_card",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("card_key", sa.String(length=40), nullable=False),
        sa.Column("cardholder_name", sa.String(length=100), nullable=False),
        sa.Column("brand", sa.String(length=10), nullable=False),
        sa.Column("last_four", sa.String(length=4), nullable=False),
        sa.Column("expiry_month", sa.Integer(), nullable=False),
        sa.Column("expiry_year", sa.Integer(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "brand IN ('VISA', 'MASTERCARD', 'AMEX')",
            name="demo_card_brand",
        ),
        sa.CheckConstraint(
            "expiry_month BETWEEN 1 AND 12",
            name="ck_demo_payment_card_expiry_month",
        ),
        sa.CheckConstraint(
            "expiry_year >= 2000",
            name="ck_demo_payment_card_expiry_year",
        ),
        sa.CheckConstraint(
            "length(last_four) = 4",
            name="ck_demo_payment_card_last_four",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_demo_payment_card_user_id",
        "demo_payment_card",
        ["user_id"],
    )
    op.create_index(
        "uq_demo_payment_card_user_id_card_key",
        "demo_payment_card",
        ["user_id", "card_key"],
        unique=True,
    )
    with op.batch_alter_table("payment_transaction") as batch_op:
        batch_op.add_column(
            sa.Column("demo_card_id", sa.Uuid(as_uuid=True), nullable=True)
        )
        batch_op.create_foreign_key(
            "fk_payment_transaction_demo_card_id_demo_payment_card",
            "demo_payment_card",
            ["demo_card_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    """Remove saved demo-card references and metadata."""
    with op.batch_alter_table("payment_transaction") as batch_op:
        batch_op.drop_constraint(
            "fk_payment_transaction_demo_card_id_demo_payment_card",
            type_="foreignkey",
        )
        batch_op.drop_column("demo_card_id")
    op.drop_index(
        "uq_demo_payment_card_user_id_card_key",
        table_name="demo_payment_card",
    )
    op.drop_index("ix_demo_payment_card_user_id", table_name="demo_payment_card")
    op.drop_table("demo_payment_card")
