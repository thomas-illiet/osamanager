from collections.abc import Callable
from functools import lru_cache

from celery import Celery
from sqlalchemy.orm import Session

from osamanager.application.service import ApplicationService
from osamanager.infrastructure.database import (
    SqlAlchemyApplicationRepository,
    create_session_factory,
)
from osamanager.infrastructure.health import DeepHealthChecker
from osamanager.infrastructure.kubernetes import KubernetesGateway
from osamanager.infrastructure.redis import RedisApplicationMutationGuard
from osamanager.infrastructure.tasks import CeleryTaskDispatcher, create_celery_app
from osamanager.settings import Settings


@lru_cache
def get_settings() -> Settings:
    """Load process settings once from environment variables and `.env`."""

    return Settings()


@lru_cache
def get_kubernetes_gateway() -> KubernetesGateway:
    """Create the cached OpenShift gateway used by request handlers."""

    return KubernetesGateway.from_kube_config(get_settings())


@lru_cache
def get_session_factory() -> Callable[[], Session]:
    """Create the cached database session factory."""

    return create_session_factory(get_settings().database_url)


@lru_cache
def get_application_repository() -> SqlAlchemyApplicationRepository:
    """Create the cached PostgreSQL application repository."""

    return SqlAlchemyApplicationRepository(get_session_factory())


@lru_cache
def get_celery_app() -> Celery:
    """Create the cached Celery app used by API request handlers."""

    return create_celery_app(get_settings())


@lru_cache
def get_task_dispatcher() -> CeleryTaskDispatcher:
    """Create the cached asynchronous operation dispatcher."""

    settings = get_settings()
    return CeleryTaskDispatcher(get_celery_app(), queue=settings.celery_queue)


@lru_cache
def get_application_mutation_guard() -> RedisApplicationMutationGuard:
    """Create the cached Redis guard used to reject concurrent mutations."""

    return RedisApplicationMutationGuard(get_settings().celery_broker_url)


@lru_cache
def get_deep_health_checker() -> DeepHealthChecker:
    """Create the cached deep health checker with lazy runtime dependency providers."""

    return DeepHealthChecker(
        settings_provider=get_settings,
        session_factory_provider=get_session_factory,
        kubernetes_gateway_provider=get_kubernetes_gateway,
    )


def get_application_service() -> ApplicationService:
    """Build an application service around the configured repository and task queue."""

    return ApplicationService(
        get_application_repository(),
        get_task_dispatcher(),
        get_kubernetes_gateway(),
        get_application_mutation_guard(),
    )
