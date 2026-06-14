from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from osamanager.application.ports import ProjectInfo
from osamanager.constants import APPLICATION_LABEL
from osamanager.infrastructure.database.models import ApplicationProjectRow
from osamanager.infrastructure.database.repository import SqlAlchemyApplicationRepository
from tests.api_helpers import assert_accepted, attach_project, create_application, execute_operation
from tests.fakes import FakeOpenShiftGateway, FakeTaskDispatcher, LocalOperationTaskRunner


def test_create_application_is_queued_then_reconciled(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    dispatcher: FakeTaskDispatcher,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify creation returns quickly and the worker later creates quota resources."""

    response = client.post(
        "/applications",
        json={"name": "billing", "env": "dev", "quota": {"hard": {"pods": "20"}}},
    )
    run_id = assert_accepted(response)

    assert dispatcher.run_ids == [run_id]
    assert gateway.cluster_resource_quotas == {}
    queued = client.get(f"/operations/{run_id}").json()
    assert queued["operation"] == "application.create"
    assert queued["startedAt"] is None

    completed = execute_operation(client, executor, run_id)

    assert completed["status"] == "succeeded"
    assert completed["result"]["application"]["name"] == "billing"
    assert completed["result"]["application"]["env"] == "dev"
    application = client.get("/applications/billing").json()
    assert application["env"] == "dev"
    assert application["status"] == "Ready"
    assert application["projectCount"] == 0
    quota = gateway.cluster_resource_quotas["app-billing"]
    assert quota["spec"]["quota"]["hard"]["pods"] == "20"
    assert quota["spec"]["selector"]["labels"]["matchLabels"][APPLICATION_LABEL] == "billing"
    assert list(gateway.project_admin_cluster_roles) == ["app-billing-namespace-admin"]
    assert gateway.project_admin_role_bindings == {}


def test_second_mutation_same_application_returns_conflict_without_dispatch(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    dispatcher: FakeTaskDispatcher,
) -> None:
    """Verify an active run rejects a second mutation for the same application name."""

    response = client.post(
        "/applications",
        json={"name": "billing", "env": "dev", "quota": {"hard": {"pods": "20"}}},
    )
    run_id = assert_accepted(response)

    conflict = client.patch(
        "/applications/billing/quota",
        json={"hard": {"pods": "40"}},
    )

    assert conflict.status_code == 409
    assert "active operation" in conflict.json()["detail"]["message"]
    assert dispatcher.run_ids == [run_id]

    execute_operation(client, executor, run_id)
    accepted_after_finish = client.patch(
        "/applications/billing/quota",
        json={"hard": {"pods": "40"}},
    )
    assert_accepted(accepted_after_finish)


def test_mutations_for_different_applications_can_be_queued_in_parallel(
    client: TestClient,
    dispatcher: FakeTaskDispatcher,
) -> None:
    """Verify the active-operation guard is scoped to one application name."""

    billing = client.post(
        "/applications",
        json={"name": "billing", "env": "prod", "quota": {"hard": {"pods": "20"}}},
    )
    crm = client.post(
        "/applications",
        json={"name": "crm", "env": "prod", "quota": {"hard": {"pods": "10"}}},
    )

    billing_run_id = assert_accepted(billing)
    crm_run_id = assert_accepted(crm)
    assert dispatcher.run_ids == [billing_run_id, crm_run_id]


def test_list_applications_can_filter_by_status(
    client: TestClient,
    repository: SqlAlchemyApplicationRepository,
) -> None:
    """Verify application listing accepts status filtering and offset pagination."""

    repository.create_application(
        name="billing",
        env="prod",
        display_name="Billing",
        quota_hard={"pods": "20"},
    )
    repository.create_application(
        name="analytics",
        env="prod",
        display_name="Analytics",
        quota_hard={"pods": "10"},
    )
    repository.create_application(
        name="crm",
        env="prod",
        display_name="CRM",
        quota_hard={"pods": "5"},
    )
    repository.set_application_status("billing", "Ready")
    repository.set_application_status("analytics", "Ready")
    repository.set_application_status("crm", "Failed")

    all_applications = client.get("/applications")
    ready = client.get("/applications", params={"status": "Ready"})
    failed = client.get("/applications", params={"status": "Failed"})
    missing = client.get("/applications", params={"status": "Pending"})
    paged = client.get("/applications", params={"limit": 2, "skip": 1})

    assert all_applications.status_code == 200
    assert [item["name"] for item in all_applications.json()] == [
        "analytics",
        "billing",
        "crm",
    ]
    assert ready.status_code == 200
    assert [item["name"] for item in ready.json()] == ["analytics", "billing"]
    assert {item["status"] for item in ready.json()} == {"Ready"}
    assert failed.status_code == 200
    assert [item["name"] for item in failed.json()] == ["crm"]
    assert missing.status_code == 200
    assert missing.json() == []
    assert paged.status_code == 200
    assert [item["name"] for item in paged.json()] == ["billing", "crm"]


def test_delete_application_removes_dynamic_access_resources(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify application deletion removes projects, quota, and dynamic access resources."""

    create_application(client, executor)
    attach_project(client, executor)

    response = client.delete("/applications/billing")
    completed = execute_operation(client, executor, assert_accepted(response))

    assert completed["status"] == "succeeded"
    assert "ns00000001" not in gateway.projects
    assert "app-billing" not in gateway.cluster_resource_quotas
    assert gateway.project_admin_role_bindings == {}
    assert gateway.project_admin_cluster_roles == {}
    assert client.get("/applications/billing").status_code == 404


def test_delete_application_rejects_legacy_external_project_without_cluster_mutation(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
    session_factory: Callable[[], Session],
) -> None:
    """Verify deletion refuses legacy external projects before mutating OpenShift."""

    gateway.projects["billing-prod"] = ProjectInfo(
        name="billing-prod",
        labels={"keep": "me"},
        annotations={"note": "kept"},
    )
    create_application(client, executor)
    attach_project(client, executor)
    with session_factory() as session, session.begin():
        session.add(
            ApplicationProjectRow(
                application_name="billing",
                project_name="billing-prod",
                managed=False,
                state="active",
            ),
        )

    response = client.delete("/applications/billing")
    run_id = assert_accepted(response)
    completed = execute_operation(client, executor, run_id)

    assert completed["status"] == "failed"
    assert "legacy external project" in completed["message"]
    assert client.get("/applications/billing").status_code == 200
    assert client.get(f"/operations/{run_id}").status_code == 200
    assert "ns00000001" in gateway.projects
    assert gateway.projects["billing-prod"].labels == {"keep": "me"}
    assert gateway.projects["billing-prod"].annotations == {"note": "kept"}
    assert "app-billing" in gateway.cluster_resource_quotas


def test_reconcile_rejects_legacy_external_project_without_cluster_mutation(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
    session_factory: Callable[[], Session],
) -> None:
    """Verify reconciliation refuses legacy external projects."""

    gateway.projects["billing-prod"] = ProjectInfo(
        name="billing-prod",
        labels={"keep": "me"},
        annotations={},
    )
    create_application(client, executor)
    with session_factory() as session, session.begin():
        session.add(
            ApplicationProjectRow(
                application_name="billing",
                project_name="billing-prod",
                managed=False,
                state="active",
            ),
        )

    response = client.post("/applications/billing/reconcile")
    completed = execute_operation(client, executor, assert_accepted(response))

    assert completed["status"] == "failed"
    assert "legacy external project" in completed["message"]
    project = gateway.projects["billing-prod"]
    assert project.labels == {"keep": "me"}
    assert project.annotations == {}


def test_reconcile_rejects_out_of_scope_managed_project_without_cluster_mutation(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    session_factory: Callable[[], Session],
) -> None:
    """Verify active managed project rows must stay within the ns scope."""

    create_application(client, executor)
    with session_factory() as session, session.begin():
        session.add(
            ApplicationProjectRow(
                application_name="billing",
                project_name="legacy00000001",
                managed=True,
                state="active",
            ),
        )

    response = client.post("/applications/billing/reconcile")
    completed = execute_operation(client, executor, assert_accepted(response))

    assert completed["status"] == "failed"
    assert "outside OSAManager scope" in completed["message"]


def test_reconcile_is_idempotent(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify explicit reconciliation returns traceable successful operations."""

    create_application(client, executor)
    attach_project(client, executor)

    first_response = client.post("/applications/billing/reconcile")
    first = execute_operation(client, executor, assert_accepted(first_response))
    second_response = client.post("/applications/billing/reconcile")
    second = execute_operation(client, executor, assert_accepted(second_response))

    assert first["status"] == "succeeded"
    assert first["applicationName"] == "billing"
    assert second["status"] == "succeeded"
    assert list(gateway.cluster_resource_quotas) == ["app-billing"]
    assert list(gateway.projects) == ["ns00000001"]
    assert list(gateway.project_admin_cluster_roles) == ["app-billing-namespace-admin"]
    assert list(gateway.project_admin_role_bindings) == [
        ("ns00000001", "app-billing-admins-namespace-admin"),
    ]


def test_reconcile_recreates_missing_project_admin_role_binding(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify explicit reconciliation restores missing project administrator access."""

    create_application(client, executor)
    attach_project(client, executor)
    gateway.project_admin_role_bindings.clear()

    response = client.post("/applications/billing/reconcile")
    completed = execute_operation(client, executor, assert_accepted(response))

    assert completed["status"] == "succeeded"
    assert list(gateway.project_admin_role_bindings) == [
        ("ns00000001", "app-billing-admins-namespace-admin"),
    ]


def test_reconcile_recreates_missing_project_admin_cluster_role(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify explicit reconciliation restores the dynamic ClusterRole."""

    create_application(client, executor)
    attach_project(client, executor)
    gateway.project_admin_cluster_roles.clear()

    response = client.post("/applications/billing/reconcile")
    completed = execute_operation(client, executor, assert_accepted(response))

    assert completed["status"] == "succeeded"
    assert list(gateway.project_admin_cluster_roles) == ["app-billing-namespace-admin"]
