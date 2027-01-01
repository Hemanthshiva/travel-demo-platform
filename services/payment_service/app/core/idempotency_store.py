"""Persistent idempotency-key expiration and archival helpers."""

from datetime import UTC, datetime, timedelta
from uuid import UUID


def expires_at(now: datetime, ttl_hours: int) -> datetime:
    """Calculate a UTC expiry for a durable idempotency operation."""
    utc_now = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
    return utc_now + timedelta(hours=ttl_hours)


def is_expired(value: datetime | None, now: datetime) -> bool:
    """Treat missing legacy expiry values as expired and compare UTC safely."""
    if value is None:
        return True
    expiry = (
        value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    )
    current = now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
    return expiry <= current


def archived_key(operation_id: UUID) -> str:
    """Free a client key after TTL without deleting financial audit records."""
    return f"expired:{operation_id.hex}"
