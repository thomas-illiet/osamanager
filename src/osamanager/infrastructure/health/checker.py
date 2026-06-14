from collections.abc import Callable
from pathlib import Path

from redis import Redis
from sqlalchemy.orm import Session

from osamanager.application.models import DeepHealthResponse, DependencyHealthCheck
from osamanager.infrastructure.health.common import (
    deep_health_response,
    error,
    safe_error_message,
    skipped,
)
from osamanager.infrastructure.health.database import (
    DATABASE_CHECK,
    DATABASE_SCHEMA_CHECK,
    check_database,
    check_database_schema,
)
from osamanager.infrastructure.health.openshift import (
    OPENSHIFT_PROJECTS_CHECK,
    OPENSHIFT_QUOTAS_CHECK,
    OPENSHIFT_RBAC_CHECK,
    KubernetesHealthGateway,
    check_openshift,
)
from osamanager.infrastructure.health.redis import (
    REDIS_BROKER_CHECK,
    REDIS_RESULT_BACKEND_CHECK,
    check_redis,
)
from osamanager.settings import Settings


class DeepHealthChecker:
    """Run strict dependency checks for the API readiness endpoint."""

    def __init__(
        self,
        *,
        settings_provider: Callable[[], Settings],
        session_factory_provider: Callable[[], Callable[[], Session]],
        kubernetes_gateway_provider: Callable[[], KubernetesHealthGateway],
        redis_factory: Callable[[str], Redis] = Redis.from_url,
        alembic_config_path: Path | None = None,
    ) -> None:
        """Create a deep health checker from lazy dependency providers."""

        self._settings_provider = settings_provider
        self._session_factory_provider = session_factory_provider
        self._kubernetes_gateway_provider = kubernetes_gateway_provider
        self._redis_factory = redis_factory
        self._alembic_config_path = alembic_config_path

    def check(self) -> DeepHealthResponse:
        """Return current readiness state for every API dependency."""

        checks: dict[str, DependencyHealthCheck] = {}
        try:
            settings = self._settings_provider()
        except Exception as error_:  # noqa: BLE001
            message = f"settings unavailable: {safe_error_message(error_)}"
            checks[DATABASE_CHECK] = error(message)
            checks[DATABASE_SCHEMA_CHECK] = skipped("database settings unavailable")
            checks[REDIS_BROKER_CHECK] = skipped("settings unavailable")
            checks[REDIS_RESULT_BACKEND_CHECK] = skipped("settings unavailable")
            checks[OPENSHIFT_PROJECTS_CHECK] = skipped("settings unavailable")
            checks[OPENSHIFT_QUOTAS_CHECK] = skipped("settings unavailable")
            checks[OPENSHIFT_RBAC_CHECK] = skipped("settings unavailable")
            return deep_health_response(checks)

        database_check = check_database(self._session_factory_provider)
        checks[DATABASE_CHECK] = database_check
        checks[DATABASE_SCHEMA_CHECK] = (
            check_database_schema(
                self._session_factory_provider,
                alembic_config_path=self._alembic_config_path,
            )
            if database_check.status == "ok"
            else skipped("database unavailable")
        )
        checks[REDIS_BROKER_CHECK] = check_redis(settings.celery_broker_url, self._redis_factory)
        checks[REDIS_RESULT_BACKEND_CHECK] = check_redis(
            settings.celery_result_backend,
            self._redis_factory,
        )
        checks.update(check_openshift(self._kubernetes_gateway_provider))
        return deep_health_response(checks)
