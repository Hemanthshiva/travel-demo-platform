"""Add durable booking inventory reservations.

Revision ID: 0002_booking_reservations
Revises: 0001_catalog_initial
Create Date: 2026-10-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_booking_reservations"
down_revision: str | Sequence[str] | None = "0001_catalog_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create persistent reservation and idempotency state."""
    op.create_table(
        "catalog_booking_reservation",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("booking_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("confirm_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("release_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("item_allocations", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'CONFIRMED', 'RELEASED')",
            name="ck_catalog_booking_reservation_status",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "booking_id", name="uq_catalog_booking_reservation_booking"
        ),
        sa.UniqueConstraint(
            "idempotency_key", name="uq_catalog_booking_reservation_idempotency"
        ),
        sa.UniqueConstraint(
            "confirm_idempotency_key",
            name="uq_catalog_booking_reservation_confirm_key",
        ),
        sa.UniqueConstraint(
            "release_idempotency_key",
            name="uq_catalog_booking_reservation_release_key",
        ),
    )


def downgrade() -> None:
    """Drop Catalog reservation state."""
    op.drop_table("catalog_booking_reservation")
