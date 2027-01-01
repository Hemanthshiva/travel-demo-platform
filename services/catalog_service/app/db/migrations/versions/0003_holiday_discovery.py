"""Add homepage metadata and flexible-season holiday discovery.

Revision ID: 0003_holiday_discovery
Revises: 0002_booking_reservations
Create Date: 2026-10-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_holiday_discovery"
down_revision: str | Sequence[str] | None = "0002_booking_reservations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add backward-compatible holiday discovery columns and index."""
    op.add_column(
        "catalog_holiday_packages",
        sa.Column(
            "is_featured", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "catalog_holiday_packages",
        sa.Column("display_period", sa.String(length=80), nullable=True),
    )
    op.add_column(
        "catalog_holiday_packages",
        sa.Column(
            "flexible_dates", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "catalog_holiday_packages",
        sa.Column("season_tags", sa.String(length=240), nullable=True),
    )
    op.add_column(
        "catalog_holiday_packages",
        sa.Column("popularity_score", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index(
        "ix_catalog_packages_featured_popularity",
        "catalog_holiday_packages",
        ["is_featured", "popularity_score"],
    )


def downgrade() -> None:
    """Remove the holiday discovery metadata."""
    op.drop_index(
        "ix_catalog_packages_featured_popularity",
        table_name="catalog_holiday_packages",
    )
    op.drop_column("catalog_holiday_packages", "popularity_score")
    op.drop_column("catalog_holiday_packages", "season_tags")
    op.drop_column("catalog_holiday_packages", "flexible_dates")
    op.drop_column("catalog_holiday_packages", "display_period")
    op.drop_column("catalog_holiday_packages", "is_featured")
