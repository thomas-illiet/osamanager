from datetime import UTC, datetime

from osamanager.application.models import ApplicationProject
from osamanager.application.ports import ApplicationRecord, OperationRun, ProjectPage, QuotaUsage
from osamanager.application.resources import (
    application_response,
    operation_run_response,
    project_page_response,
    quota_status_response,
)


def test_application_response_maps_database_record() -> None:
    """Verify application records map to compact API responses."""

    response = application_response(
        ApplicationRecord(
            name="billing",
            env="prod",
            display_name="Billing",
            quota_hard={"pods": "20"},
            status="Ready",
            project_count=1,
        ),
    )

    assert response.name == "billing"
    assert response.env == "prod"
    assert response.display_name == "Billing"
    assert response.quota.hard == {"pods": "20"}
    assert response.cluster_resource_quota_name == "app-billing"
    assert response.project_count == 1
    assert response.status == "Ready"


def test_project_page_response_maps_cursor() -> None:
    """Verify project pages map their cursor into the API response."""

    response = project_page_response(
        ProjectPage(
            items=[ApplicationProject(name="ns00000001", managed=True)],
            next_cursor="ns00000001",
        ),
    )

    assert response.items[0].name == "ns00000001"
    assert response.next_cursor == "ns00000001"


def test_quota_status_response_maps_live_usage() -> None:
    """Verify live quota usage maps into the public API response."""

    response = quota_status_response(
        application_name="billing",
        usage=QuotaUsage(hard={"pods": "20"}, used={"pods": "7"}),
    )

    assert response.application_name == "billing"
    assert response.cluster_resource_quota_name == "app-billing"
    assert response.total.hard == {"pods": "20"}
    assert response.total.used == {"pods": "7"}


def test_operation_run_response_maps_worker_timestamps_and_result() -> None:
    """Verify operation runs map queue and worker timestamps into the API response."""

    response = operation_run_response(
        OperationRun(
            id="run-1",
            application_name="billing",
            operation="application.attach_project",
            status="succeeded",
            payload={},
            result={"project": {"name": "ns00000001", "managed": True}},
            celery_task_id="task-1",
            message="done",
            queued_at=datetime(2026, 6, 12, 10, 15, 30, tzinfo=UTC),
            worker_started_at=datetime(2026, 6, 12, 10, 15, 31, tzinfo=UTC),
            finished_at=datetime(2026, 6, 12, 10, 15, 32, tzinfo=UTC),
        ),
    )

    assert response.operation == "application.attach_project"
    assert response.status == "succeeded"
    assert response.result == {"project": {"name": "ns00000001", "managed": True}}
    assert response.queued_at == "2026-06-12T10:15:30Z"
    assert response.started_at == "2026-06-12T10:15:31Z"
    assert response.finished_at == "2026-06-12T10:15:32Z"
