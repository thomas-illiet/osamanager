from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from osamanager.application.ports import ProjectInfo
from osamanager.constants import (
    APPLICATION_LABEL,
    ENVIRONMENT_LABEL,
    KUBERNETES_RBAC_GROUP,
    MANAGED_ANNOTATION,
    OPENSHIFT_DESCRIPTION_ANNOTATION,
    OPENSHIFT_DISPLAY_NAME_ANNOTATION,
    PROJECT_APPLICATION_LABEL,
    PROJECT_SEQUENCE_MAX,
)
from osamanager.infrastructure.database.models import ApplicationProjectRow
from osamanager.infrastructure.database.repository import SqlAlchemyApplicationRepository
from tests.api_helpers import assert_accepted, attach_project, create_application, execute_operation
from tests.fakes import FakeOpenShiftGateway, LocalOperationTaskRunner


def test_allocate_managed_project(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify project allocation is performed by the worker and returned in the run result."""

    create_application(client, executor)

    response = client.post("/applications/billing/projects")
    run_id = assert_accepted(response)
    assert gateway.projects == {}

    completed = execute_operation(client, executor, run_id)

    assert completed["result"]["project"] == {"name": "ns00000001", "managed": True}
    project = gateway.projects["ns00000001"]
    assert project.labels[APPLICATION_LABEL] == "billing"
    assert project.labels[ENVIRONMENT_LABEL] == "prod"
    assert project.labels[PROJECT_APPLICATION_LABEL] == "billing"
    assert project.annotations[MANAGED_ANNOTATION] == "true"
    assert project.annotations[OPENSHIFT_DISPLAY_NAME_ANNOTATION] == "Billing"
    assert (
        project.annotations[OPENSHIFT_DESCRIPTION_ANNOTATION]
        == "Managed by OSAManager for application billing."
    )
    role_binding = gateway.project_admin_role_bindings[
        ("ns00000001", "app-billing-admins-namespace-admin")
    ]
    assert role_binding["metadata"]["namespace"] == "ns00000001"
    assert role_binding["metadata"]["labels"][APPLICATION_LABEL] == "billing"
    assert role_binding["roleRef"] == {
        "apiGroup": KUBERNETES_RBAC_GROUP,
        "kind": "ClusterRole",
        "name": "app-billing-namespace-admin",
    }
    assert role_binding["subjects"] == [
        {
            "apiGroup": KUBERNETES_RBAC_GROUP,
            "kind": "Group",
            "name": "app-billing-admins",
        },
    ]

    application_response = client.get("/applications/billing")
    assert application_response.json()["projectCount"] == 1
    projects_response = client.get("/applications/billing/projects")
    assert projects_response.json() == {
        "items": [{"name": "ns00000001", "managed": True}],
        "nextCursor": None,
    }


def test_list_projects_is_cursor_paginated(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify project listing uses cursor pagination."""

    create_application(client, executor)
    for _ in range(3):
        attach_project(client, executor)

    first = client.get("/applications/billing/projects", params={"limit": 2})
    assert first.status_code == 200
    first_body = first.json()
    assert first_body == {
        "items": [
            {"name": "ns00000001", "managed": True},
            {"name": "ns00000002", "managed": True},
        ],
        "nextCursor": "ns00000002",
    }

    second = client.get(
        "/applications/billing/projects",
        params={"limit": 2, "cursor": first_body["nextCursor"]},
    )
    assert second.status_code == 200
    assert second.json() == {
        "items": [{"name": "ns00000003", "managed": True}],
        "nextCursor": None,
    }
    assert sorted(gateway.project_admin_role_bindings) == [
        ("ns00000001", "app-billing-admins-namespace-admin"),
        ("ns00000002", "app-billing-admins-namespace-admin"),
        ("ns00000003", "app-billing-admins-namespace-admin"),
    ]


def test_list_registered_projects_filters_state_and_uses_limit_skip(
    client: TestClient,
    executor: LocalOperationTaskRunner,
) -> None:
    """Verify global project inventory is DB-backed, filtered, and offset-paginated."""

    create_application(client, executor, name="billing")
    attach_project(client, executor, name="billing")
    create_application(client, executor, name="crm")
    attach_project(client, executor, name="crm")
    delete_response = client.delete("/applications/billing/projects/ns00000001")
    execute_operation(client, executor, assert_accepted(delete_response))
    attach_project(client, executor, name="billing")

    active = client.get("/projects")
    deleted = client.get("/projects", params={"state": "deleted"})
    first_all = client.get("/projects", params={"state": "all", "limit": 2, "skip": 0})

    assert active.status_code == 200
    assert active.json() == {
        "items": [
            {
                "name": "ns00000002",
                "managed": True,
                "applicationName": "crm",
                "state": "active",
            },
            {
                "name": "ns00000003",
                "managed": True,
                "applicationName": "billing",
                "state": "active",
            },
        ],
        "limit": 100,
        "skip": 0,
    }
    assert deleted.status_code == 200
    assert deleted.json() == {
        "items": [
            {
                "name": "ns00000001",
                "managed": True,
                "applicationName": "billing",
                "state": "deleted",
            },
        ],
        "limit": 100,
        "skip": 0,
    }
    assert first_all.status_code == 200
    assert first_all.json() == {
        "items": [
            {
                "name": "ns00000001",
                "managed": True,
                "applicationName": "billing",
                "state": "deleted",
            },
            {
                "name": "ns00000002",
                "managed": True,
                "applicationName": "crm",
                "state": "active",
            },
        ],
        "limit": 2,
        "skip": 0,
    }

    second_all = client.get(
        "/projects",
        params={"state": "all", "limit": 2, "skip": 2},
    )

    assert second_all.status_code == 200
    assert second_all.json() == {
        "items": [
            {
                "name": "ns00000003",
                "managed": True,
                "applicationName": "billing",
                "state": "active",
            },
        ],
        "limit": 2,
        "skip": 2,
    }


def test_attach_rejects_manual_project_payload(
    client: TestClient,
    executor: LocalOperationTaskRunner,
) -> None:
    """Verify project attachment rejects legacy manual payloads."""

    create_application(client, executor)

    response = client.post(
        "/applications/billing/projects",
        json={"name": "billing-prod", "mode": "adopt"},
    )

    assert response.status_code == 422


def test_allocation_skips_existing_generated_project(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify allocation skips generated names already present in OpenShift."""

    gateway.projects["ns00000001"] = ProjectInfo(
        name="ns00000001",
        labels={"keep": "me"},
        annotations={},
    )
    create_application(client, executor)

    completed = attach_project(client, executor)

    assert completed["result"]["project"] == {"name": "ns00000002", "managed": True}
    assert gateway.projects["ns00000001"].labels == {"keep": "me"}
    assert gateway.projects["ns00000002"].labels[APPLICATION_LABEL] == "billing"
    assert gateway.projects["ns00000002"].labels[ENVIRONMENT_LABEL] == "prod"
    assert gateway.projects["ns00000002"].labels[PROJECT_APPLICATION_LABEL] == "billing"


def test_list_unmanaged_projects_returns_only_problematic_namespaces(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
    session_factory: Callable[[], Session],
) -> None:
    """Verify project discovery only returns generated namespaces with issues."""

    create_application(client, executor)
    attach_project(client, executor)
    gateway.projects["ns00000002"] = ProjectInfo(
        name="ns00000002",
        labels={APPLICATION_LABEL: "billing"},
        annotations={MANAGED_ANNOTATION: "true"},
    )
    gateway.projects["ns00000003"] = ProjectInfo(
        name="ns00000003",
        labels={},
        annotations={},
    )
    gateway.projects["ns00000004"] = ProjectInfo(
        name="ns00000004",
        labels={APPLICATION_LABEL: "billing"},
        annotations={MANAGED_ANNOTATION: "true"},
    )
    gateway.projects["ns00000005"] = ProjectInfo(
        name="ns00000005",
        labels={APPLICATION_LABEL: "crm"},
        annotations={MANAGED_ANNOTATION: "true"},
    )
    gateway.projects["billing-prod"] = ProjectInfo(
        name="billing-prod",
        labels={},
        annotations={},
    )
    with session_factory() as session, session.begin():
        session.add_all(
            [
                ApplicationProjectRow(
                    application_name="billing",
                    project_name="ns00000003",
                    managed=True,
                    state="active",
                ),
                ApplicationProjectRow(
                    application_name="billing",
                    project_name="ns00000004",
                    managed=False,
                    state="active",
                ),
                ApplicationProjectRow(
                    application_name="billing",
                    project_name="ns00000005",
                    managed=True,
                    state="active",
                ),
            ],
        )

    response = client.get("/projects/unmanaged")

    assert response.status_code == 200
    assert response.json() == {
        "count": 4,
        "items": [
            {
                "name": "ns00000002",
                "clusterApplicationName": "billing",
                "databaseApplicationName": None,
                "databaseManaged": None,
                "managedAnnotation": "true",
                "issues": ["missingDatabaseAttachment"],
            },
            {
                "name": "ns00000003",
                "clusterApplicationName": None,
                "databaseApplicationName": "billing",
                "databaseManaged": True,
                "managedAnnotation": None,
                "issues": ["managedAnnotationNotTrue", "missingApplicationLabel"],
            },
            {
                "name": "ns00000004",
                "clusterApplicationName": "billing",
                "databaseApplicationName": "billing",
                "databaseManaged": False,
                "managedAnnotation": "true",
                "issues": ["legacyDatabaseAttachment"],
            },
            {
                "name": "ns00000005",
                "clusterApplicationName": "crm",
                "databaseApplicationName": "billing",
                "databaseManaged": True,
                "managedAnnotation": "true",
                "issues": ["conflictingApplicationLabel"],
            },
        ],
    }


def test_list_unmanaged_projects_returns_empty_when_namespaces_are_clean(
    client: TestClient,
    executor: LocalOperationTaskRunner,
) -> None:
    """Verify clean generated namespaces are excluded from discovery output."""

    create_application(client, executor)
    attach_project(client, executor)

    response = client.get("/projects/unmanaged")

    assert response.status_code == 200
    assert response.json() == {"count": 0, "items": []}


def test_detached_project_number_is_not_reused(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify detached generated project numbers are never reused."""

    create_application(client, executor)
    attach_project(client, executor)

    delete_response = client.delete("/applications/billing/projects/ns00000001")
    delete_run_id = assert_accepted(delete_response)
    completed_delete = execute_operation(client, executor, delete_run_id)
    second = attach_project(client, executor)

    assert completed_delete["status"] == "succeeded"
    assert "ns00000001" not in gateway.projects
    assert ("ns00000001", "app-billing-admins-namespace-admin") not in (
        gateway.project_admin_role_bindings
    )
    assert "ns00000002" in gateway.projects
    assert second["result"]["project"] == {"name": "ns00000002", "managed": True}


def test_exhausted_project_sequence_marks_operation_failed(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    repository: SqlAlchemyApplicationRepository,
) -> None:
    """Verify sequence exhaustion is exposed through the operation status."""

    create_application(client, executor)
    repository.set_allocation_sequence(PROJECT_SEQUENCE_MAX)

    response = client.post("/applications/billing/projects")
    completed = execute_operation(client, executor, assert_accepted(response))

    assert completed["status"] == "failed"
    assert "exhausted" in completed["message"]
    assert client.get("/applications/billing").json()["status"] == "Failed"
