from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from osamanager.application.models import ApplicationProject
from osamanager.application.statuses import RegisteredProjectStateFilter


@dataclass(slots=True)
class ProjectInfo:
    """Minimal project metadata required by application ownership rules."""

    name: str
    labels: dict[str, str]
    annotations: dict[str, str]


@dataclass(slots=True)
class ApplicationRecord:
    """Current persisted application state."""

    name: str
    env: str
    display_name: str | None
    quota_hard: dict[str, str]
    status: str
    project_count: int


@dataclass(slots=True)
class QuotaUsage:
    """Aggregate ClusterResourceQuota usage read from OpenShift."""

    hard: dict[str, str]
    used: dict[str, str]


@dataclass(slots=True)
class ProjectPage:
    """Cursor-paginated application project result."""

    items: list[ApplicationProject]
    next_cursor: str | None


@dataclass(slots=True)
class RegisteredProjectRecord:
    """Database project attachment exposed by the global project inventory."""

    application_name: str
    project_name: str
    managed: bool
    state: str


@dataclass(slots=True)
class ActiveProjectAttachment:
    """Active database attachment for one generated OpenShift project."""

    application_name: str
    project_name: str
    managed: bool


@dataclass(slots=True)
class OperationRun:
    """Traceable asynchronous operation execution state."""

    id: str
    application_name: str
    operation: str
    status: str
    payload: dict[str, Any]
    result: dict[str, Any] | None
    celery_task_id: str | None
    message: str | None
    queued_at: datetime
    worker_started_at: datetime | None
    finished_at: datetime | None


@runtime_checkable
class ApplicationRepository(Protocol):
    """Port implemented by the PostgreSQL-backed application store."""

    def create_application(
        self,
        *,
        name: str,
        env: str,
        display_name: str | None,
        quota_hard: Mapping[str, str],
        actor: str | None = None,
    ) -> ApplicationRecord:
        """Create one application state row and audit the operation."""

        ...

    def list_applications(
        self,
        *,
        status: str | None = None,
        limit: int,
        skip: int,
    ) -> list[ApplicationRecord]:
        """List current applications, optionally filtered by status."""

        ...

    def get_application(self, name: str) -> ApplicationRecord:
        """Read one application by name."""

        ...

    def application_exists(self, name: str) -> bool:
        """Return whether one application exists."""

        ...

    def update_quota(
        self,
        name: str,
        hard: Mapping[str, str],
        *,
        actor: str | None = None,
    ) -> ApplicationRecord:
        """Replace an application's quota and audit the operation."""

        ...

    def set_application_status(self, name: str, status: str) -> ApplicationRecord:
        """Update the current application status."""

        ...

    def delete_application(self, name: str, *, actor: str | None = None) -> None:
        """Delete one application and audit the operation."""

        ...

    def list_application_projects(
        self,
        name: str,
        *,
        limit: int,
        cursor: str | None,
    ) -> ProjectPage:
        """List active projects attached to one application."""

        ...

    def list_registered_projects(
        self,
        *,
        limit: int,
        skip: int,
        state: RegisteredProjectStateFilter,
    ) -> list[RegisteredProjectRecord]:
        """List database-registered projects across all applications."""

        ...

    def list_active_project_attachments_by_names(
        self,
        project_names: Sequence[str],
    ) -> list[ActiveProjectAttachment]:
        """Return active project attachments matching the supplied project names."""

        ...

    def get_application_project(self, name: str, project_name: str) -> ApplicationProject:
        """Read one active application project attachment."""

        ...

    def allocate_project(
        self,
        name: str,
        *,
        project_exists: Callable[[str], bool],
        actor: str | None = None,
    ) -> ApplicationProject:
        """Reserve the next project number and create the active attachment."""

        ...

    def detach_project(
        self,
        name: str,
        project_name: str,
        *,
        actor: str | None = None,
    ) -> None:
        """Mark one active project attachment as detached and audit the operation."""

        ...

    def create_operation_run(
        self,
        *,
        run_id: str | None = None,
        application_name: str,
        operation: str,
        payload: Mapping[str, Any],
    ) -> OperationRun:
        """Create an operation run in queued state."""

        ...

    def get_operation_run(self, run_id: str) -> OperationRun:
        """Read one asynchronous operation run."""

        ...

    def mark_operation_dispatched(
        self,
        run_id: str,
        *,
        celery_task_id: str,
    ) -> OperationRun:
        """Store the Celery task id assigned to one operation run."""

        ...

    def start_operation_run(self, run_id: str) -> OperationRun:
        """Mark one operation run as actively executing in a worker."""

        ...

    def finish_operation_run(
        self,
        run_id: str,
        *,
        status: str,
        message: str | None,
        result: Mapping[str, Any] | None = None,
    ) -> OperationRun:
        """Finish an operation run with its final status and optional result."""

        ...

    def set_allocation_sequence(self, last_allocated: int) -> None:
        """Set the global allocation cursor for administrative use or tests."""

        ...


@runtime_checkable
class TaskDispatcher(Protocol):
    """Port implemented by asynchronous operation queues."""

    def enqueue_operation(self, operation: str, run_id: str) -> str:
        """Enqueue an operation-specific worker task and return its backend id."""

        ...


@runtime_checkable
class ApplicationMutationGuard(Protocol):
    """Port implemented by an application-scoped active mutation lock."""

    def acquire(
        self,
        *,
        application_name: str,
        run_id: str,
        operation: str,
    ) -> None:
        """Acquire the active mutation lease or raise a conflict."""

        ...

    def release(
        self,
        *,
        application_name: str,
        run_id: str,
        operation: str,
    ) -> None:
        """Release the active mutation lease if it still belongs to the operation."""

        ...


class NoopApplicationMutationGuard:
    """Mutation guard used by tests that do not exercise enqueue locking."""

    def acquire(
        self,
        *,
        application_name: str,
        run_id: str,
        operation: str,
    ) -> None:
        """Return a lease without coordinating with an external lock service."""

        _ = application_name, run_id, operation

    def release(
        self,
        *,
        application_name: str,
        run_id: str,
        operation: str,
    ) -> None:
        """Ignore release for no-op leases."""

        _ = application_name, run_id, operation


@runtime_checkable
class OpenShiftGateway(Protocol):
    """Port implemented by infrastructure adapters that reconcile OpenShift resources."""

    def list_projects(self) -> list[ProjectInfo]:
        """List OpenShift Projects with metadata needed by management diagnostics."""

        ...

    def read_project_info(self, name: str) -> ProjectInfo:
        """Read project labels and annotations required for ownership checks."""

        ...

    def create_project(
        self,
        name: str,
        *,
        labels: Mapping[str, str],
        annotations: Mapping[str, str],
    ) -> None:
        """Create an OpenShift project with the requested metadata."""

        ...

    def patch_project_metadata(
        self,
        name: str,
        *,
        labels: Mapping[str, str | None],
        annotations: Mapping[str, str | None],
    ) -> None:
        """Patch project labels and annotations, removing keys whose value is None."""

        ...

    def delete_project(self, name: str) -> None:
        """Delete one OpenShift project by name."""

        ...

    def ensure_project_admin_cluster_role(self, application_name: str) -> None:
        """Create or update application administrator permissions outside namespaces."""

        ...

    def delete_project_admin_cluster_role(self, application_name: str) -> None:
        """Delete application administrator permissions outside namespaces."""

        ...

    def ensure_project_admin_role_binding(self, project_name: str, application_name: str) -> None:
        """Create or update application administrator access in one project."""

        ...

    def delete_project_admin_role_binding(self, project_name: str, application_name: str) -> None:
        """Delete application administrator access from one project."""

        ...

    def ensure_cluster_resource_quota(
        self,
        application_name: str,
        hard: Mapping[str, str],
    ) -> None:
        """Create or update the ClusterResourceQuota for an application."""

        ...

    def read_cluster_resource_quota_status(self, application_name: str) -> QuotaUsage:
        """Read aggregate ClusterResourceQuota hard limits and usage for an application."""

        ...

    def delete_cluster_resource_quota(self, name: str) -> None:
        """Delete one ClusterResourceQuota by name."""

        ...
