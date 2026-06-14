from dataclasses import dataclass

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from osamanager.api.dependencies import get_deep_health_checker
from osamanager.application.models import DeepHealthResponse, DependencyHealthCheck
from osamanager.infrastructure.health import DeepHealthChecker
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError
from osamanager.main import create_app

ALEMBIC_HEAD = "bbd3821dc6eb"


@dataclass(frozen=True, slots=True)
class FakeSettings:
    """Settings subset used by deep health checks."""

    celery_broker_url: str = "redis://broker/0"
    celery_result_backend: str = "redis://backend/1"


class FakeRedis:
    """Redis client fake returning a configurable PING result."""

    def __init__(self, *, ping_result: bool = True) -> None:
        """Create a fake Redis client."""

        self._ping_result = ping_result
        self.closed = False

    def ping(self) -> bool:
        """Return the configured PING result."""

        return self._ping_result

    def close(self) -> None:
        """Record that the client was closed."""

        self.closed = True


class FakeKubernetesHealthGateway:
    """Kubernetes health gateway fake with optional per-probe failures."""

    def __init__(self, *, failing_check: str | None = None) -> None:
        """Create a fake Kubernetes health gateway."""

        self._failing_check = failing_check

    def check_projects_api(self) -> None:
        """Verify the fake Project API."""

        self._raise_if_failing("projects")

    def check_cluster_resource_quotas_api(self) -> None:
        """Verify the fake ClusterResourceQuota API."""

        self._raise_if_failing("quotas")

    def check_rbac_api(self) -> None:
        """Verify the fake RBAC API."""

        self._raise_if_failing("rbac")

    def _raise_if_failing(self, check_name: str) -> None:
        """Raise a normalized Kubernetes error for the configured probe."""

        if self._failing_check == check_name:
            raise KubernetesApiError(403, "Forbidden", f"{check_name} denied")


class StaticDeepHealthChecker:
    """Deep health checker fake returning a fixed response."""

    def __init__(self, response: DeepHealthResponse) -> None:
        """Create a fake checker."""

        self._response = response

    def check(self) -> DeepHealthResponse:
        """Return the fixed deep health response."""

        return self._response


def _session_factory(revision: str | None = ALEMBIC_HEAD) -> sessionmaker[Session]:
    """Return an in-memory database with an Alembic version table."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE alembic_version (version_num VARCHAR(32))")
        if revision is not None:
            connection.exec_driver_sql(
                "INSERT INTO alembic_version (version_num) VALUES (?)",
                (revision,),
            )
    return sessionmaker(bind=engine, expire_on_commit=False)


def _healthy_response() -> DeepHealthResponse:
    """Return a fixed successful deep health response."""

    return DeepHealthResponse(
        status="ok",
        checks={
            "database": DependencyHealthCheck(status="ok"),
            "databaseSchema": DependencyHealthCheck(
                status="ok",
                details={"current": ALEMBIC_HEAD, "head": ALEMBIC_HEAD},
            ),
            "redisBroker": DependencyHealthCheck(status="ok"),
            "redisResultBackend": DependencyHealthCheck(status="ok"),
            "openshiftProjects": DependencyHealthCheck(status="ok"),
            "openshiftQuotas": DependencyHealthCheck(status="ok"),
            "openshiftRbac": DependencyHealthCheck(status="ok"),
        },
    )


def _deep_health_client(checker: StaticDeepHealthChecker) -> TestClient:
    """Return a test client overriding the deep health checker dependency."""

    app = create_app()
    app.dependency_overrides[get_deep_health_checker] = lambda: checker
    return TestClient(app)


def test_health_liveness_remains_lightweight() -> None:
    """Verify the existing liveness endpoint remains unchanged."""

    with _deep_health_client(StaticDeepHealthChecker(_healthy_response())) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_deep_health_endpoint_returns_ok_when_all_checks_pass() -> None:
    """Verify the deep health endpoint returns HTTP 200 for healthy dependencies."""

    with _deep_health_client(StaticDeepHealthChecker(_healthy_response())) as client:
        response = client.get("/health/deep")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "checks": {
            "database": {"status": "ok"},
            "databaseSchema": {
                "status": "ok",
                "details": {"current": ALEMBIC_HEAD, "head": ALEMBIC_HEAD},
            },
            "redisBroker": {"status": "ok"},
            "redisResultBackend": {"status": "ok"},
            "openshiftProjects": {"status": "ok"},
            "openshiftQuotas": {"status": "ok"},
            "openshiftRbac": {"status": "ok"},
        },
    }


def test_deep_health_endpoint_returns_unavailable_when_one_check_fails() -> None:
    """Verify failed dependency checks produce HTTP 503 while keeping all details."""

    body = _healthy_response()
    body.status = "error"
    body.checks["redisBroker"] = DependencyHealthCheck(
        status="error",
        message="connection refused",
    )

    with _deep_health_client(StaticDeepHealthChecker(body)) as client:
        response = client.get("/health/deep")

    assert response.status_code == 503
    assert response.json()["status"] == "error"
    assert set(response.json()["checks"]) == {
        "database",
        "databaseSchema",
        "redisBroker",
        "redisResultBackend",
        "openshiftProjects",
        "openshiftQuotas",
        "openshiftRbac",
    }
    assert response.json()["checks"]["redisBroker"] == {
        "status": "error",
        "message": "connection refused",
    }


def test_deep_health_openapi_documents_success_and_failure_examples() -> None:
    """Verify the deep health route is documented with success and failure examples."""

    with _deep_health_client(StaticDeepHealthChecker(_healthy_response())) as client:
        schema = client.get("/openapi.json").json()

    operation = schema["paths"]["/health/deep"]["get"]
    assert operation["operationId"] == "checkDeepHealth"
    assert operation["tags"] == ["Health"]
    assert operation["responses"]["200"]["content"]["application/json"]["example"]["status"] == "ok"
    assert (
        operation["responses"]["503"]["content"]["application/json"]["example"]["status"] == "error"
    )


def test_deep_health_checker_reports_all_dependencies_healthy() -> None:
    """Verify the real checker composes successful dependency probes."""

    redis_urls: list[str] = []

    def redis_factory(url: str) -> FakeRedis:
        redis_urls.append(url)
        return FakeRedis()

    checker = DeepHealthChecker(
        settings_provider=FakeSettings,
        session_factory_provider=_session_factory,
        kubernetes_gateway_provider=FakeKubernetesHealthGateway,
        redis_factory=redis_factory,
    )

    result = checker.check()

    assert result.status == "ok"
    assert redis_urls == ["redis://broker/0", "redis://backend/1"]
    assert {name: check.status for name, check in result.checks.items()} == {
        "database": "ok",
        "databaseSchema": "ok",
        "redisBroker": "ok",
        "redisResultBackend": "ok",
        "openshiftProjects": "ok",
        "openshiftQuotas": "ok",
        "openshiftRbac": "ok",
    }
    assert result.checks["databaseSchema"].details == {
        "current": ALEMBIC_HEAD,
        "head": ALEMBIC_HEAD,
    }


def test_deep_health_checker_reports_failures_without_short_circuiting() -> None:
    """Verify independent dependency failures are reported in one response."""

    def redis_factory(url: str) -> FakeRedis:
        if url == "redis://broker/0":
            message = "redis://user:secret@broker/0 refused"
            raise ConnectionError(message)
        return FakeRedis()

    checker = DeepHealthChecker(
        settings_provider=FakeSettings,
        session_factory_provider=_session_factory,
        kubernetes_gateway_provider=lambda: FakeKubernetesHealthGateway(failing_check="quotas"),
        redis_factory=redis_factory,
    )

    result = checker.check()

    assert result.status == "error"
    assert result.checks["database"].status == "ok"
    assert result.checks["redisBroker"].status == "error"
    assert "secret" not in str(result.checks["redisBroker"].message)
    assert result.checks["redisResultBackend"].status == "ok"
    assert result.checks["openshiftProjects"].status == "ok"
    assert result.checks["openshiftQuotas"].status == "error"
    assert result.checks["openshiftRbac"].status == "ok"


def test_deep_health_checker_marks_dependents_skipped_when_settings_are_invalid() -> None:
    """Verify base configuration errors produce a structured unavailable response."""

    def raise_settings_error() -> FakeSettings:
        message = "OSAM_DATABASE_URL must be set"
        raise ValueError(message)

    checker = DeepHealthChecker(
        settings_provider=raise_settings_error,
        session_factory_provider=_session_factory,
        kubernetes_gateway_provider=FakeKubernetesHealthGateway,
        redis_factory=lambda _url: FakeRedis(),
    )

    result = checker.check()

    assert result.status == "error"
    assert result.checks["database"].status == "error"
    assert "OSAM_DATABASE_URL must be set" in str(result.checks["database"].message)
    assert result.checks["databaseSchema"].status == "skipped"
    assert result.checks["redisBroker"].status == "skipped"
    assert result.checks["redisResultBackend"].status == "skipped"
    assert result.checks["openshiftProjects"].status == "skipped"
    assert result.checks["openshiftQuotas"].status == "skipped"
    assert result.checks["openshiftRbac"].status == "skipped"
