"""Allow the explicit AI demo booking-reference prefix.

Revision ID: 0002_ai_demo_booking_reference
Revises: 0001_booking_lifecycle
Create Date: 2026-10-06
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_ai_demo_booking_reference"
down_revision: str | Sequence[str] | None = "0001_booking_lifecycle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Expand references to fit DEMO-AI- and a ten-character random suffix."""
    with op.batch_alter_table("booking") as batch_op:
        batch_op.alter_column(
            "booking_reference",
            existing_type=sa.String(length=10),
            type_=sa.String(length=18),
            existing_nullable=False,
        )


def downgrade() -> None:
    """Restore the previous width after AI demo bookings are removed."""
    with op.batch_alter_table("booking") as batch_op:
        batch_op.alter_column(
            "booking_reference",
            existing_type=sa.String(length=18),
            type_=sa.String(length=10),
            existing_nullable=False,
        )
