"""Seed-time invalidation tests for Groq holiday cache entries."""

from collections.abc import Iterator

import pytest
from redis import Redis

from services.catalog_service.app.db import cache_invalidation


class FakeRedis:
    def __init__(self) -> None:
        self.match: str | None = None
        self.scan_count: int | None = None
        self.deleted: list[str] = []
        self.closed = False

    def scan_iter(self, match: str, count: int) -> Iterator[str]:
        self.match = match
        self.scan_count = count
        yield "groq:holidays:paris:2027-06:2:criteria"
        yield "groq:holidays:kyoto:any:1:criteria"

    def unlink(self, *names: str) -> int:
        self.deleted.extend(names)
        return len(names)

    def close(self) -> None:
        self.closed = True


def test_invalidation_scans_and_unlinks_only_groq_holiday_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_redis = FakeRedis()

    def create_client(
        _cls: type[Redis], _url: str, *, decode_responses: bool
    ) -> FakeRedis:
        assert decode_responses is True
        return fake_redis

    monkeypatch.setattr(Redis, "from_url", classmethod(create_client))

    invalidated = cache_invalidation.invalidate_groq_holiday_cache(
        "redis://test:6379/1"
    )

    assert invalidated == 2
    assert fake_redis.match == "groq:*"
    assert fake_redis.scan_count == 500
    assert fake_redis.deleted == [
        "groq:holidays:paris:2027-06:2:criteria",
        "groq:holidays:kyoto:any:1:criteria",
    ]
    assert fake_redis.closed
