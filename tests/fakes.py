from collections.abc import Callable, Mapping
from copy import deepcopy
from typing import Any, cast

from osamanager.application.operations import (
    APPLICATION_ATTACH_PROJECT,
    APPLICATION_CREATE,
    APPLICATION_DELETE,
    APPLICATION_DETACH_PROJECT,
    APPLICATION_RECONCILE,
    APPLICATION_UPDATE_QUOTA,
    active_operation_conflict_message,
)
from osamanager.application.ports import (
    ApplicationMutationGuard,
    ApplicationRepository,
    NoopApplicationMutationGuard,
    ProjectInfo,
    QuotaUsage,
)
from osamanager.domain.errors import ConflictError
from osamanager.domain.naming import (
    application_admin_cluster_role_name,
    cluster_resource_quota_name,
    project_admin_role_binding_name,
)
from osamanager.domain.scope import (
    ensure_cluster_resource_quota_name_in_scope,
    ensure_project_name_in_scope,
)
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError
from osamanager.infrastructure.kubernetes.resources import (
    cluster_resource_quota_body,
    project_admin_cluster_role_body,
    project_admin_role_binding_body,
)
from osamanager.tasks.applications import (
    create_application,
    delete_application,
    reconcile_application,
    update_quota,
)
from osamanager.tasks.projects import create_project, delete_project
from osamanager.tasks.runtime import OperationTaskDependencies


class FakeOpenShiftGateway:
    """In-memory OpenShift gateway used by service and API tests."""

    def __init__(self) -> None:
        """Initialize empty in-memory OpenShift resources."""

        self.projects: dict[str, ProjectInfo] = {}
        self.cluster_resource_quotas: dict[str, dict[str, Any]] = {}
        self.project_admin_cluster_roles: dict[str, dict[str, Any]] = {}
        self.project_admin_role_bindings: dict[tuple[str, str], dict[str, Any]] = {}

    def read_project_info(self, name: str) -> ProjectInfo:
        """Return project metadata or raise a Kubernetes not-found error."""

        ensure_project_name_in_scope(name)
        if name not in self.projects:
            raise KubernetesApiError(404, "Not Found", f"project {name} not found")
        project = self.projects[name]
        return ProjectInfo(
            name=project.name,
            labels=dict(project.labels),
            annotations=dict(project.annotations),
        )

    def list_projects(self) -> list[ProjectInfo]:
        """Return every in-memory project without applying OSAManager scope checks."""

        return [
            ProjectInfo(
                name=project.name,
                labels=dict(project.labels),
                annotations=dict(project.annotations),
            )
            for project in sorted(self.projects.values(), key=lambda item: item.name)
        ]

    def create_project(
        self,
        name: str,
        *,
        labels: Mapping[str, str],
        annotations: Mapping[str, str],
    ) -> None:
        """Create an in-memory project or raise a Kubernetes conflict."""

        ensure_project_name_in_scope(name)
        if name in self.projects:
            raise KubernetesApiError(409, "AlreadyExists", f"project {name} exists")
        self.projects[name] = ProjectInfo(
            name=name,
            labels=dict(labels),
            annotations=dict(annotations),
        )

    def patch_project_metadata(
        self,
        name: str,
        *,
        labels: Mapping[str, str | None],
        annotations: Mapping[str, str | None],
    ) -> None:
        """Patch in-memory project labels and annotations."""

        ensure_project_name_in_scope(name)
        project = self.read_project_info(name)
        self._patch_map(project.labels, labels)
        self._patch_map(project.annotations, annotations)
        self.projects[name] = project

    def delete_project(self, name: str) -> None:
        """Delete an in-memory project or raise a Kubernetes not-found error."""

        ensure_project_name_in_scope(name)
        if name not in self.projects:
            raise KubernetesApiError(404, "Not Found", f"project {name} not found")
        del self.projects[name]
        for key in [key for key in self.project_admin_role_bindings if key[0] == name]:
            del self.project_admin_role_bindings[key]

    def ensure_project_admin_cluster_role(self, application_name: str) -> None:
        """Store the expected application administrator ClusterRole body in memory."""

        name = application_admin_cluster_role_name(application_name)
        body = project_admin_cluster_role_body(application_name)
        self.project_admin_cluster_roles[name] = deepcopy(body)

    def delete_project_admin_cluster_role(self, application_name: str) -> None:
        """Delete an in-memory ClusterRole or raise a Kubernetes not-found error."""

        name = application_admin_cluster_role_name(application_name)
        if name not in self.project_admin_cluster_roles:
            raise KubernetesApiError(404, "Not Found", f"clusterrole {name} not found")
        del self.project_admin_cluster_roles[name]

    def ensure_project_admin_role_binding(
        self,
        project_name: str,
        application_name: str,
    ) -> None:
        """Store the expected project administrator RoleBinding body in memory."""

        ensure_project_name_in_scope(project_name)
        body = project_admin_role_binding_body(project_name, application_name)
        name = project_admin_role_binding_name(application_name)
        self.project_admin_role_bindings[(project_name, name)] = deepcopy(body)

    def delete_project_admin_role_binding(self, project_name: str, application_name: str) -> None:
        """Delete an in-memory RoleBinding or raise a Kubernetes not-found error."""

        ensure_project_name_in_scope(project_name)
        name = project_admin_role_binding_name(application_name)
        key = (project_name, name)
        if key not in self.project_admin_role_bindings:
            raise KubernetesApiError(404, "Not Found", f"rolebinding {name} not found")
        del self.project_admin_role_bindings[key]

    def ensure_cluster_resource_quota(
        self,
        application_name: str,
        hard: Mapping[str, str],
    ) -> None:
        """Store the expected ClusterResourceQuota body in memory."""

        name = cluster_resource_quota_name(application_name)
        ensure_cluster_resource_quota_name_in_scope(name)
        body = cluster_resource_quota_body(application_name, hard)
        self.cluster_resource_quotas[name] = deepcopy(body)

    def read_cluster_resource_quota_status(self, application_name: str) -> QuotaUsage:
        """Return aggregate in-memory ClusterResourceQuota status."""

        name = cluster_resource_quota_name(application_name)
        ensure_cluster_resource_quota_name_in_scope(name)
        if name not in self.cluster_resource_quotas:
            raise KubernetesApiError(404, "Not Found", f"quota {name} not found")
        quota = self.cluster_resource_quotas[name]
        status = _mapping(quota.get("status"))
        total = _mapping(status.get("total"))
        hard = _string_mapping(total.get("hard"))
        if not hard:
            spec = _mapping(quota.get("spec"))
            quota_spec = _mapping(spec.get("quota"))
            hard = _string_mapping(quota_spec.get("hard"))
        return QuotaUsage(hard=hard, used=_string_mapping(total.get("used")))

    def delete_cluster_resource_quota(self, name: str) -> None:
        """Delete an in-memory quota or raise a Kubernetes not-found error."""

        ensure_cluster_resource_quota_name_in_scope(name)
        if name not in self.cluster_resource_quotas:
            raise KubernetesApiError(404, "Not Found", f"quota {name} not found")
        del self.cluster_resource_quotas[name]

    def _patch_map(self, target: dict[str, str], patch: Mapping[str, str | None]) -> None:
        """Apply Kubernetes-style merge patch values to a metadata map."""

        for key, value in patch.items():
            if value is None:
                target.pop(key, None)
            else:
                target[key] = value


class FakeTaskDispatcher:
    """In-memory task dispatcher used by API tests."""

    def __init__(self) -> None:
        """Initialize the dispatched task list."""

        self.operations: list[str] = []
        self.run_ids: list[str] = []

    def enqueue_operation(self, operation: str, run_id: str) -> str:
        """Record a queued operation without executing it."""

        self.operations.append(operation)
        self.run_ids.append(run_id)
        return f"fake-task-{len(self.run_ids)}"


class FakeApplicationMutationGuard:
    """In-memory mutation guard used by API tests."""

    def __init__(self) -> None:
        """Initialize the active operation map."""

        self._active_operations: dict[str, tuple[str, str]] = {}

    def acquire(
        self,
        *,
        application_name: str,
        run_id: str,
        operation: str,
    ) -> None:
        """Acquire one application lock or raise a conflict."""

        active = self._active_operations.get(application_name)
        if active is not None:
            active_run_id, active_operation = active
            raise ConflictError(
                active_operation_conflict_message(
                    application_name,
                    run_id=active_run_id,
                    operation=active_operation,
                )
            )
        self._active_operations[application_name] = (run_id, operation)

    def release(
        self,
        *,
        application_name: str,
        run_id: str,
        operation: str,
    ) -> None:
        """Release the active operation if the owner matches."""

        if self._active_operations.get(application_name) == (run_id, operation):
            del self._active_operations[application_name]


class LocalOperationTaskRunner:
    """Execute dedicated task modules without a Celery worker."""

    def __init__(
        self,
        repository: ApplicationRepository,
        gateway: FakeOpenShiftGateway,
        mutation_guard: ApplicationMutationGuard | None = None,
    ) -> None:
        """Create a local task runner for tests."""

        self._repository = repository
        self._mutation_guard = mutation_guard or NoopApplicationMutationGuard()
        self._dependencies = OperationTaskDependencies(
            repository=repository,
            gateway=gateway,
            mutation_guard=self._mutation_guard,
        )
        self._executors: dict[str, Callable[[str, OperationTaskDependencies], None]] = {
            APPLICATION_CREATE: create_application.execute,
            APPLICATION_UPDATE_QUOTA: update_quota.execute,
            APPLICATION_ATTACH_PROJECT: create_project.execute,
            APPLICATION_DETACH_PROJECT: delete_project.execute,
            APPLICATION_RECONCILE: reconcile_application.execute,
            APPLICATION_DELETE: delete_application.execute,
        }

    def execute(self, run_id: str) -> None:
        """Execute the dedicated task matching the persisted operation."""

        operation = self._repository.get_operation_run(run_id).operation
        self._executors[operation](run_id, self._dependencies)


class FailingQuotaGateway(FakeOpenShiftGateway):
    """OpenShift gateway that rejects quota reconciliation."""

    def ensure_cluster_resource_quota(
        self,
        application_name: str,
        hard: Mapping[str, str],
    ) -> None:
        """Raise a forbidden error whenever quota reconciliation is attempted."""

        _ = application_name, hard
        raise KubernetesApiError(403, "Forbidden", "quota denied by OpenShift")


class FailingRoleBindingGateway(FakeOpenShiftGateway):
    """OpenShift gateway that rejects project admin RoleBinding reconciliation."""

    def ensure_project_admin_role_binding(
        self,
        project_name: str,
        application_name: str,
    ) -> None:
        """Raise a forbidden error whenever RoleBinding reconciliation is attempted."""

        _ = project_name, application_name
        raise KubernetesApiError(403, "Forbidden", "rolebinding denied by OpenShift")


class FailingClusterRoleGateway(FakeOpenShiftGateway):
    """OpenShift gateway that rejects project admin ClusterRole reconciliation."""

    def ensure_project_admin_cluster_role(self, application_name: str) -> None:
        """Raise a forbidden error whenever ClusterRole reconciliation is attempted."""

        _ = application_name
        raise KubernetesApiError(403, "Forbidden", "clusterrole denied by OpenShift")


def _mapping(value: object) -> Mapping[str, Any]:
    """Return mapping-like fake Kubernetes fields as a Mapping."""

    if isinstance(value, Mapping):
        return cast("Mapping[str, Any]", value)
    return {}


def _string_mapping(value: object) -> dict[str, str]:
    """Normalize fake Kubernetes quantity mappings into string dictionaries."""

    if not isinstance(value, Mapping):
        return {}
    return {str(key): str(quantity) for key, quantity in value.items()}
