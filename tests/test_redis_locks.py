from typing import Any

import pytest

from osamanager.infrastructure.redis import redis_locks


class FakeRedisClient:
    """Redis client fake recording mutation guard calls."""

    def __init__(self) -> None:
        """Initialize recorded Redis calls."""

        self.set_calls: list[dict[str, Any]] = []

    def set(self, key: str, value: str, *, nx: bool, ex: int) -> bool:
        """Record SET arguments and simulate a successful lock acquisition."""

        self.set_calls.append({"key": key, "value": value, "nx": nx, "ex": ex})
        return True

    def get(self, _key: str) -> None:
        """Return no conflicting lock value."""

    def eval(self, *_args: object) -> int:
        """Simulate a successful compare-and-delete script call."""

        return 1


def test_redis_mutation_guard_sets_expiring_lease(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify mutation leases cannot remain stale forever after worker crashes."""

    client = FakeRedisClient()

    def fake_from_url(*_args: object, **_kwargs: object) -> FakeRedisClient:
        return client

    monkeypatch.setattr(redis_locks.Redis, "from_url", fake_from_url)
    guard = redis_locks.RedisApplicationMutationGuard(
        "redis://redis:6379/0",
        ttl_seconds=42,
    )

    guard.acquire(application_name="billing", run_id="run-1", operation="application.create")

    assert client.set_calls == [
        {
            "key": "osamanager:application-mutation:billing",
            "value": '{"operation":"application.create","runId":"run-1"}',
            "nx": True,
            "ex": 42,
        }
    ]
