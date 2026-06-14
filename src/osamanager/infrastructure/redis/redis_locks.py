import json

from redis import Redis

from osamanager.application.operations import active_operation_conflict_message
from osamanager.domain.errors import ConflictError

APPLICATION_MUTATION_KEY_PREFIX = "osamanager:application-mutation"
APPLICATION_MUTATION_TTL_SECONDS = 1_800
COMPARE_AND_DELETE_SCRIPT = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
end
return 0
"""


class RedisApplicationMutationGuard:
    """Redis-backed guard allowing one queued or running mutation per application."""

    def __init__(
        self,
        redis_url: str,
        *,
        ttl_seconds: int = APPLICATION_MUTATION_TTL_SECONDS,
    ) -> None:
        """Create a mutation guard backed by Redis string keys."""

        self._client: Redis = Redis.from_url(redis_url, decode_responses=True)
        self._ttl_seconds = max(ttl_seconds, 1)

    def acquire(
        self,
        *,
        application_name: str,
        run_id: str,
        operation: str,
    ) -> None:
        """Acquire the application mutation lease using Redis SET NX."""

        if self._client.set(
            _key(application_name),
            _lease_value(run_id=run_id, operation=operation),
            nx=True,
            ex=self._ttl_seconds,
        ):
            return

        active_run_id, active_operation = _parse_lease_value(
            self._client.get(_key(application_name)),
        )
        raise ConflictError(
            active_operation_conflict_message(
                application_name,
                run_id=active_run_id,
                operation=active_operation,
            )
        )

    def release(
        self,
        *,
        application_name: str,
        run_id: str,
        operation: str,
    ) -> None:
        """Release the lease only if the Redis value still belongs to this run."""

        self._client.eval(
            COMPARE_AND_DELETE_SCRIPT,
            1,
            _key(application_name),
            _lease_value(run_id=run_id, operation=operation),
        )


def _key(application_name: str) -> str:
    """Return the Redis key for one application mutation guard."""

    return f"{APPLICATION_MUTATION_KEY_PREFIX}:{application_name}"


def _lease_value(*, run_id: str, operation: str) -> str:
    """Serialize a mutation lease into a stable Redis string value."""

    return json.dumps(
        {"operation": operation, "runId": run_id},
        separators=(",", ":"),
        sort_keys=True,
    )


def _parse_lease_value(value: object) -> tuple[str | None, str | None]:
    """Return run metadata from a Redis lease value when it is still parseable."""

    if not isinstance(value, str):
        return None, None
    try:
        payload = json.loads(value)
    except json.JSONDecodeError:
        return None, None
    if not isinstance(payload, dict):
        return None, None
    run_id = payload.get("runId")
    operation = payload.get("operation")
    return (
        run_id if isinstance(run_id, str) else None,
        operation if isinstance(operation, str) else None,
    )
