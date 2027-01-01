"""Redis-backed JSON cache and deterministic search-key generation."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from typing import Protocol, cast
from urllib.parse import urlencode

from pydantic import BaseModel
from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)


class JSONCache(Protocol):
    """Small interface used by search orchestration and deterministic tests."""

    async def get(self, key: str) -> object | None: ...

    async def set(self, key: str, value: object, ttl_seconds: int) -> None: ...

    async def ping(self) -> bool: ...


class RedisJSONCache:
    """Store JSON values in Redis; cache outages never fail a catalog search."""

    def __init__(self, client: Redis) -> None:
        self._client = client

    async def get(self, key: str) -> object | None:
        try:
            value = cast(str | None, await self._client.get(key))
        except RedisError:
            logger.warning("Redis read failed; bypassing the search cache")
            return None
        if value is None:
            return None
        try:
            return cast(object, json.loads(value))
        except (TypeError, json.JSONDecodeError):
            logger.warning("Invalid cached search result; treating it as a miss")
            return None

    async def set(self, key: str, value: object, ttl_seconds: int) -> None:
        try:
            serialized = json.dumps(value, separators=(",", ":"))
            await self._client.set(key, serialized, ex=ttl_seconds)
        except (RedisError, TypeError, ValueError):
            logger.warning("Redis write failed; returning the uncached search result")

    async def ping(self) -> bool:
        return bool(await self._client.ping())


async def read_cached_model[CachedModel: BaseModel](
    cache: JSONCache, key: str, model_type: type[CachedModel]
) -> CachedModel | None:
    """Validate a cached JSON payload before returning it to a caller."""
    payload = await cache.get(key)
    if payload is None:
        return None
    try:
        return model_type.model_validate(payload)
    except (TypeError, ValueError):
        logger.warning("Cached search payload did not match its response schema")
        return None


async def write_cached_model(
    cache: JSONCache, key: str, model: BaseModel, ttl_seconds: int
) -> None:
    """Serialize a Pydantic response using JSON-compatible primitive values."""
    await cache.set(key, model.model_dump(mode="json"), ttl_seconds)


def make_cache_key(search_type: str, params: Mapping[str, object]) -> str:
    """Build a versioned cache key from lexically sorted query parameters."""
    pairs: list[tuple[str, str]] = []
    for name in sorted(params):
        value = params[name]
        if value is None:
            continue
        values = value if isinstance(value, list) else [value]
        for item in values:
            pairs.append((name, str(item)))
    return f"search:v1:{search_type}:{urlencode(sorted(pairs))}"
