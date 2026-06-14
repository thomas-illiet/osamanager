from collections.abc import Callable
from contextlib import suppress
from typing import Any

from celery import Celery

from osamanager.application.models import ApplicationProject
from osamanager.application.operations import APPLICATION_DETACH_PROJECT
from osamanager.application.ports import OperationRun
from osamanager.application.reconciler import ApplicationReconciler
from osamanager.application.resources import application_response
from osamanager.application.statuses import (
    APPLICATION_STATUS_FAILED,
    APPLICATION_STATUS_READY,
    OPERATION_STATUS_FAILED,
    OPERATION_STATUS_SUCCEEDED,
)
from osamanager.domain.errors import ConflictError, ServiceError
from osamanager.domain.scope import ensure_managed_project_in_scope
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError
from osamanager.tasks.names import DELETE_PROJECT_TASK
from osamanager.tasks.runtime import OperationTaskDependencies, release_mutation_guard

RECONCILE_PAGE_SIZE = 1000


def execute(run_id: str, dependencies: OperationTaskDependencies) -> None:
    """Execute the project deletion task."""

    queued_run = dependencies.repository.get_operation_run(run_id)
    try:
        with dependencies.operation_lock.lock(queued_run.application_name):
            run = dependencies.repository.start_operation_run(run_id)
            _ensure_expected_operation(run)

            project_name = str(run.payload["project"])
            project = dependencies.repository.get_application_project(
                run.application_name,
                project_name,
            )
            reconciler = ApplicationReconciler(dependencies.gateway)
            ensure_managed_project_in_scope(project)
            reconciler.delete_project_if_present(project.name)

            dependencies.repository.detach_project(run.application_name, project_name)
            _reconcile_application(dependencies, run.application_name)
            dependencies.repository.finish_operation_run(
                run_id,
                status=OPERATION_STATUS_SUCCEEDED,
                message="Project is detached and application resources are synchronized.",
                result={
                    "project": {"name": project_name, "detached": True},
                    "application": _application_result(dependencies, run.application_name)[
                        "application"
                    ],
                },
            )
    except KubernetesApiError as error:
        _finish_failed_operation(dependencies, queued_run, error.public_message)
    except ServiceError as error:
        _finish_failed_operation(dependencies, queued_run, error.message)
    except Exception as error:  # noqa: BLE001
        _finish_failed_operation(dependencies, queued_run, str(error))
    finally:
        release_mutation_guard(
            dependencies,
            application_name=queued_run.application_name,
            run_id=queued_run.id,
            operation=queued_run.operation,
        )


def register(
    celery_app: Celery,
    dependencies_factory: Callable[[], OperationTaskDependencies],
) -> None:
    """Register the project deletion task on a Celery app."""

    @celery_app.task(name=DELETE_PROJECT_TASK)
    def delete_project(run_id: str) -> None:
        execute(run_id, dependencies_factory())


def _ensure_expected_operation(run: OperationRun) -> None:
    """Reject a run delivered to the wrong task."""

    if run.operation == APPLICATION_DETACH_PROJECT:
        return

    message = (
        f"operation run {run.id!r} contains {run.operation!r}, "
        f"expected {APPLICATION_DETACH_PROJECT!r}"
    )
    raise ConflictError(message)


def _reconcile_application(dependencies: OperationTaskDependencies, name: str) -> None:
    """Apply OpenShift resources derived from the latest persisted state."""

    application = dependencies.repository.get_application(name)
    reconciler = ApplicationReconciler(dependencies.gateway)
    reconciler.reconcile(application, _load_all_projects(dependencies, name))
    dependencies.repository.set_application_status(name, APPLICATION_STATUS_READY)


def _load_all_projects(
    dependencies: OperationTaskDependencies,
    name: str,
) -> list[ApplicationProject]:
    """Load every active project for reconciliation using repository pagination."""

    projects: list[ApplicationProject] = []
    cursor: str | None = None
    while True:
        page = dependencies.repository.list_application_projects(
            name,
            limit=RECONCILE_PAGE_SIZE,
            cursor=cursor,
        )
        projects.extend(page.items)
        if page.next_cursor is None:
            return projects
        cursor = page.next_cursor


def _application_result(dependencies: OperationTaskDependencies, name: str) -> dict[str, Any]:
    """Return a JSON-ready application result envelope."""

    return {
        "application": application_response(
            dependencies.repository.get_application(name),
        ).model_dump(by_alias=True),
    }


def _finish_failed_operation(
    dependencies: OperationTaskDependencies,
    run: OperationRun,
    message: str,
) -> None:
    """Persist operation failure and mark the application failed when it exists."""

    with suppress(ServiceError):
        dependencies.repository.set_application_status(
            run.application_name, APPLICATION_STATUS_FAILED
        )

    dependencies.repository.finish_operation_run(
        run.id,
        status=OPERATION_STATUS_FAILED,
        message=message,
        result=None,
    )
