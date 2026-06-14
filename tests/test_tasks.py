import pytest

from osamanager.application.operations import (
    APPLICATION_ATTACH_PROJECT,
    APPLICATION_CREATE,
    APPLICATION_DELETE,
    APPLICATION_DETACH_PROJECT,
    APPLICATION_RECONCILE,
    APPLICATION_UPDATE_QUOTA,
)
from osamanager.infrastructure.database.repository import SqlAlchemyApplicationRepository
from osamanager.tasks.applications.update_quota import execute as execute_update_quota
from osamanager.tasks.names import TASK_NAME_BY_OPERATION, task_name_for_operation
from osamanager.tasks.runtime import OperationTaskDependencies
from tests.fakes import FakeOpenShiftGateway


def test_operation_task_mapping_is_explicit() -> None:
    """Verify each operation dispatches to its dedicated Celery task."""

    assert dict(TASK_NAME_BY_OPERATION) == {
        APPLICATION_CREATE: "osamanager.application.create",
        APPLICATION_UPDATE_QUOTA: "osamanager.application.update_quota",
        APPLICATION_ATTACH_PROJECT: "osamanager.project.create",
        APPLICATION_DETACH_PROJECT: "osamanager.project.delete",
        APPLICATION_RECONCILE: "osamanager.application.reconcile",
        APPLICATION_DELETE: "osamanager.application.delete",
    }
    assert task_name_for_operation(APPLICATION_CREATE) == "osamanager.application.create"

    with pytest.raises(ValueError, match="unsupported operation"):
        task_name_for_operation("application.unknown")


def test_dedicated_task_fails_run_with_unexpected_operation(
    repository: SqlAlchemyApplicationRepository,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify a run delivered to the wrong dedicated task fails cleanly."""

    run = repository.create_operation_run(
        application_name="billing",
        operation=APPLICATION_CREATE,
        payload={"env": "prod", "quota": {"hard": {"pods": "20"}}},
    )

    execute_update_quota(
        run.id,
        OperationTaskDependencies(repository=repository, gateway=gateway),
    )

    failed = repository.get_operation_run(run.id)
    assert failed.status == "failed"
    assert failed.message is not None
    assert "expected 'application.update_quota'" in failed.message
