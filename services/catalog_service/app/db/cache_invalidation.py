"""Targeted invalidation for cached Groq holiday fallback results."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Protocol, cast

from redis import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)
_CACHE_PATTERN = "groq:*"
_SCAN_BATCH_SIZE = 500


class RedisCacheInvalidator(Protocol):
    """Synchronous Redis operations needed by the seed command."""

    def scan_iter(self, match: str, count: int) -> Iterator[str]: ...

    def unlink(self, *names: str) -> int: ...

    def close(self) -> None: ...


class RedisClientFactory(Protocol):
    def __call__(
        self, url: str, *, decode_responses: bool
    ) -> RedisCacheInvalidator: ...


def invalidate_groq_holiday_cache(redis_url: str) -> int:
    """Delete only Groq holiday entries with SCAN and batched UNLINK."""
    factory = cast(RedisClientFactory, cast(object, Redis.from_url))
    client = factory(redis_url, decode_responses=True)
    deleted = 0
    batch: list[str] = []
    try:
        for key in client.scan_iter(match=_CACHE_PATTERN, count=_SCAN_BATCH_SIZE):
            batch.append(key)
            if len(batch) >= _SCAN_BATCH_SIZE:
                deleted += client.unlink(*batch)
                batch.clear()
        if batch:
            deleted += client.unlink(*batch)
    except RedisError:
        logger.warning("Could not invalidate Groq holiday cache after catalog seed")
    finally:
        client.close()
    return deleted
