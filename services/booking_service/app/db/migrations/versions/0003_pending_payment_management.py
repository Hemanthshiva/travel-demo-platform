"""Allow durable idempotency records for payment retries.

Revision ID: 0003_pending_payment_management
Revises: 0002_ai_demo_booking_reference
Create Date: 2026-10-09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_pending_payment_management"
down_revision: str | Sequence[str] | None = "0002_ai_demo_booking_reference"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Permit PAYMENT in the booking operation type constraint."""
    with op.batch_alter_table("booking_operation") as batch_op:
        batch_op.drop_constraint("booking_operation_type", type_="check")
        batch_op.create_check_constraint(
            "booking_operation_type",
            "operation_type IN ('CREATE', 'CANCEL', 'PAYMENT')",
        )


def downgrade() -> None:
    """Remove payment retry operations from the allowed types."""
    with op.batch_alter_table("booking_operation") as batch_op:
        batch_op.drop_constraint("booking_operation_type", type_="check")
        batch_op.create_check_constraint(
            "booking_operation_type",
            "operation_type IN ('CREATE', 'CANCEL')",
        )
