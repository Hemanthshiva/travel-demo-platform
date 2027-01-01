"""SQLAlchemy models owned by the User Service."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Table,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Base class for User Service tables."""


auth_users = Table(
    "users",
    Base.metadata,
    Column("id", Uuid(as_uuid=True), primary_key=True),
    info={"external": True},
)


class SearchType(StrEnum):
    """Supported saved search types."""

    FLIGHT = "FLIGHT"
    HOTEL = "HOTEL"
    HOLIDAY = "HOLIDAY"
    COMBINED = "COMBINED"


class UserProfile(Base):
    """Preferences owned by a single authenticated Auth Service user."""

    __tablename__: str = "user_profile"

    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    preferred_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="GBP", server_default="GBP"
    )
    preferred_language: Mapped[str] = mapped_column(
        String(35), nullable=False, default="en-GB", server_default="en-GB"
    )
    notification_opt_in: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class SavedSearch(Base):
    """A validated search definition belonging to one authenticated user."""

    __tablename__: str = "saved_search"
    __table_args__: tuple[object, ...] = (
        Index("ix_saved_search_user_id", "user_id"),
        Index("ix_saved_search_user_id_search_type", "user_id", "search_type"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    search_type: Mapped[SearchType] = mapped_column(
        Enum(
            SearchType,
            name="saved_search_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda values: [value.value for value in values],
        ),
        nullable=False,
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    search_parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
