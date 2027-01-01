"""Create User Service profiles and saved searches.

Revision ID: 0001_user_profiles
Revises:
Create Date: 2026-10-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_user_profiles"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create user preferences and saved-search tables."""
    op.create_table(
        "user_profile",
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "preferred_currency",
            sa.String(length=3),
            server_default="GBP",
            nullable=False,
        ),
        sa.Column(
            "preferred_language",
            sa.String(length=35),
            server_default="en-GB",
            nullable=False,
        ),
        sa.Column(
            "notification_opt_in",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "saved_search",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("search_type", sa.String(length=8), nullable=False),
        sa.Column("display_name", sa.String(length=120), nullable=False),
        sa.Column("search_parameters", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "search_type IN ('FLIGHT', 'HOTEL', 'HOLIDAY', 'COMBINED')",
            name="saved_search_type",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_saved_search_user_id", "saved_search", ["user_id"])
    op.create_index(
        "ix_saved_search_user_id_search_type",
        "saved_search",
        ["user_id", "search_type"],
    )


def downgrade() -> None:
    """Drop User Service tables and indexes."""
    op.drop_index("ix_saved_search_user_id_search_type", table_name="saved_search")
    op.drop_index("ix_saved_search_user_id", table_name="saved_search")
    op.drop_table("saved_search")
    op.drop_table("user_profile")
