from collections.abc import Callable

from redis import Redis

from osamanager.application.models import DependencyHealthCheck
from osamanager.infrastructure.health.common import error, ok, safe_error_message

REDIS_BROKER_CHECK = "redisBroker"
REDIS_RESULT_BACKEND_CHECK = "redisResultBackend"


def check_redis(
    redis_url: str,
    redis_factory: Callable[[str], Redis],
) -> DependencyHealthCheck:
    """Verify one Redis URL accepts PING."""

    client: Redis | None = None
    try:
        client = redis_factory(redis_url)
        if client.ping() is not True:
            return error("unexpected Redis PING response")
    except Exception as error_:  # noqa: BLE001
        return error(safe_error_message(error_))
    finally:
        if client is not None:
            client.close()
    return ok()
