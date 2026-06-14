from collections.abc import Callable
from typing import NoReturn

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from osamanager.application.service import ApplicationService
from osamanager.infrastructure.database.models import AuditEventRow
from osamanager.infrastructure.database.repository import SqlAlchemyApplicationRepository
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError
from osamanager.main import create_app
from tests.api_helpers import assert_accepted
from tests.fakes import (
    FailingClusterRoleGateway,
    FailingQuotaGateway,
    FailingRoleBindingGateway,
    FakeOpenShiftGateway,
    FakeTaskDispatcher,
    LocalOperationTaskRunner,
)


class BodyLeakingQuotaStatusGateway(FakeOpenShiftGateway):
    """Gateway fake that raises a Kubernetes error containing a sensitive body."""

    def read_cluster_resource_quota_status(self, application_name: str) -> NoReturn:
        """Raise a forbidden error with a body that must not reach API clients."""

        _ = application_name
        raise KubernetesApiError(403, "Forbidden", "secret token from upstream")


def test_maps_openshift_errors_to_operation_failure(
    repository: SqlAlchemyApplicationRepository,
    session_factory: Callable[[], Session],
) -> None:
    """Verify Kubernetes failures become failed operation runs and audit events."""

    gateway = FailingQuotaGateway()
    dispatcher = FakeTaskDispatcher()
    app = create_app(ApplicationService(repository, dispatcher, gateway))

    with TestClient(app) as client:
        response = client.post(
            "/applications",
            json={
                "name": "billing",
                "env": "prod",
                "quota": {"hard": {"pods": "20"}},
            },
        )
        run_id = assert_accepted(response)
        LocalOperationTaskRunner(repository, gateway).execute(run_id)
        completed = client.get(f"/operations/{run_id}").json()

    assert completed["status"] == "failed"
    assert repository.get_application("billing").status == "Failed"
    with session_factory() as session:
        actions = [
            row.action for row in session.query(AuditEventRow).order_by(AuditEventRow.created_at)
        ]
    assert "application.created" in actions
    assert "operation.finished" in actions
    assert completed["message"] == "Forbidden"


def test_maps_role_binding_errors_to_operation_failure(
    repository: SqlAlchemyApplicationRepository,
) -> None:
    """Verify RoleBinding failures become failed operation runs."""

    gateway = FailingRoleBindingGateway()
    dispatcher = FakeTaskDispatcher()
    app = create_app(ApplicationService(repository, dispatcher, gateway))

    with TestClient(app) as client:
        create_response = client.post(
            "/applications",
            json={
                "name": "billing",
                "env": "prod",
                "quota": {"hard": {"pods": "20"}},
            },
        )
        create_run_id = assert_accepted(create_response)
        runner = LocalOperationTaskRunner(repository, gateway)
        runner.execute(create_run_id)

        attach_response = client.post("/applications/billing/projects")
        attach_run_id = assert_accepted(attach_response)
        runner.execute(attach_run_id)
        completed = client.get(f"/operations/{attach_run_id}").json()

    assert completed["status"] == "failed"
    assert repository.get_application("billing").status == "Failed"
    assert completed["message"] == "Forbidden"


def test_maps_cluster_role_errors_to_operation_failure(
    repository: SqlAlchemyApplicationRepository,
) -> None:
    """Verify dynamic ClusterRole failures become failed operation runs."""

    gateway = FailingClusterRoleGateway()
    dispatcher = FakeTaskDispatcher()
    app = create_app(ApplicationService(repository, dispatcher, gateway))

    with TestClient(app) as client:
        response = client.post(
            "/applications",
            json={
                "name": "billing",
                "env": "prod",
                "quota": {"hard": {"pods": "20"}},
            },
        )
        run_id = assert_accepted(response)
        LocalOperationTaskRunner(repository, gateway).execute(run_id)
        completed = client.get(f"/operations/{run_id}").json()

    assert completed["status"] == "failed"
    assert repository.get_application("billing").status == "Failed"
    assert completed["message"] == "Forbidden"


def test_public_kubernetes_errors_are_redacted(
    repository: SqlAlchemyApplicationRepository,
) -> None:
    """Verify raw upstream Kubernetes bodies are not returned to API clients."""

    repository.create_application(
        name="billing",
        env="prod",
        display_name=None,
        quota_hard={"pods": "20"},
    )
    gateway = BodyLeakingQuotaStatusGateway()
    app = create_app(ApplicationService(repository, FakeTaskDispatcher(), gateway))

    with TestClient(app) as client:
        response = client.get("/applications/billing/quota/status")

    assert response.status_code == 403
    assert response.json() == {
        "detail": {
            "message": "Forbidden",
            "reason": "Forbidden",
            "upstreamStatus": 403,
        }
    }


def test_create_application_rejects_initial_projects(client: TestClient) -> None:
    """Verify application creation rejects embedded project lists."""

    response = client.post(
        "/applications",
        json={
            "name": "billing",
            "env": "prod",
            "quota": {"hard": {"pods": "20"}},
            "projects": [{"name": "billing-dev", "managed": True}],
        },
    )

    assert response.status_code == 422


def test_invalid_application_name_returns_validation_error(client: TestClient) -> None:
    """Verify invalid application names are rejected by request validation."""

    response = client.post(
        "/applications",
        json={"name": "Billing", "env": "prod", "quota": {"hard": {"pods": "20"}}},
    )

    assert response.status_code == 422


def test_create_application_requires_env(client: TestClient) -> None:
    """Verify application creation requires an environment label."""

    response = client.post(
        "/applications",
        json={"name": "billing", "quota": {"hard": {"pods": "20"}}},
    )

    assert response.status_code == 422


def test_invalid_env_returns_validation_error(client: TestClient) -> None:
    """Verify invalid environment labels are rejected by request validation."""

    response = client.post(
        "/applications",
        json={"name": "billing", "env": "Prod!", "quota": {"hard": {"pods": "20"}}},
    )

    assert response.status_code == 422


def test_malformed_quota_returns_validation_error(client: TestClient) -> None:
    """Verify malformed quota payloads are rejected by request validation."""

    response = client.post(
        "/applications",
        json={"name": "billing", "env": "prod", "quota": {"hard": "pods=20"}},
    )

    assert response.status_code == 422
