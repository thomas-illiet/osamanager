from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from typing import Protocol

from redis import Redis
from redis.exceptions import LockError

from osamanager.application.ports import (
    ApplicationMutationGuard,
    ApplicationRepository,
    NoopApplicationMutationGuard,
    OpenShiftGateway,
)
from osamanager.settings import Settings

APPLICATION_LOCK_TIMEOUT_SECONDS = 1_800


class ApplicationOperationLock(Protocol):
    """Serialize worker operations that target the same application."""

    def lock(self, application_name: str) -> AbstractContextManager[None]:
        """Return a context manager that holds the application lock."""

        ...


class NoopApplicationOperationLock:
    """In-process lock implementation used by unit tests."""

    def lock(self, application_name: str) -> AbstractContextManager[None]:
        """Return a context manager that does not block."""

        _ = application_name
        return nullcontext()


class RedisApplicationOperationLock:
    """Serialize worker operations targeting the same application with Redis locks."""

    def __init__(
        self,
        redis_url: str,
        *,
        timeout_seconds: int = APPLICATION_LOCK_TIMEOUT_SECONDS,
    ) -> None:
        """Create a Redis-backed lock factory."""

        self._client: Redis = Redis.from_url(redis_url)
        self._timeout_seconds = timeout_seconds

    @contextmanager
    def lock(self, application_name: str) -> Iterator[None]:
        """Hold an application-specific Redis lock for the current worker."""

        lock = self._client.lock(
            f"osamanager:application-operation:{application_name}",
            timeout=self._timeout_seconds,
        )
        acquired = lock.acquire(blocking=True)
        if not acquired:
            message = f"could not acquire operation lock for application {application_name!r}"
            raise RuntimeError(message)

        try:
            yield
        finally:
            with suppress(LockError):
                lock.release()


@dataclass(frozen=True, slots=True)
class OperationTaskDependencies:
    """Dependencies required by one dedicated operation task."""

    repository: ApplicationRepository
    gateway: OpenShiftGateway
    operation_lock: ApplicationOperationLock = field(default_factory=NoopApplicationOperationLock)
    mutation_guard: ApplicationMutationGuard = field(default_factory=NoopApplicationMutationGuard)


def build_operation_task_dependencies(settings: Settings) -> OperationTaskDependencies:
    """Build fresh worker dependencies for one Celery task invocation."""

    from osamanager.infrastructure.database import (  # noqa: PLC0415
        SqlAlchemyApplicationRepository,
        create_session_factory,
    )
    from osamanager.infrastructure.kubernetes import KubernetesGateway  # noqa: PLC0415
    from osamanager.infrastructure.redis import RedisApplicationMutationGuard  # noqa: PLC0415

    return OperationTaskDependencies(
        repository=SqlAlchemyApplicationRepository(create_session_factory(settings.database_url)),
        gateway=KubernetesGateway.from_kube_config(settings),
        operation_lock=RedisApplicationOperationLock(settings.celery_broker_url),
        mutation_guard=RedisApplicationMutationGuard(settings.celery_broker_url),
    )


def release_mutation_guard(
    dependencies: OperationTaskDependencies,
    *,
    application_name: str,
    run_id: str,
    operation: str,
) -> None:
    """Release an operation's enqueue guard after the worker reaches a terminal path."""

    dependencies.mutation_guard.release(
        application_name=application_name,
        run_id=run_id,
        operation=operation,
    )
