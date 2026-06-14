from collections.abc import Callable
from typing import Any
from uuid import uuid4

from osamanager.application.models import (
    ApplicationCreate,
    ApplicationProjectPage,
    ApplicationQuotaStatusResponse,
    ApplicationResponse,
    OperationRunResponse,
    ProblematicProject,
    ProblematicProjectIssue,
    ProblematicProjectsResponse,
    QuotaUpdate,
    RegisteredProjectPage,
)
from osamanager.application.operations import (
    APPLICATION_ATTACH_PROJECT,
    APPLICATION_CREATE,
    APPLICATION_DELETE,
    APPLICATION_DETACH_PROJECT,
    APPLICATION_RECONCILE,
    APPLICATION_UPDATE_QUOTA,
)
from osamanager.application.ports import (
    ActiveProjectAttachment,
    ApplicationMutationGuard,
    ApplicationRepository,
    NoopApplicationMutationGuard,
    OpenShiftGateway,
    ProjectInfo,
    TaskDispatcher,
)
from osamanager.application.resources import (
    application_response,
    operation_run_response,
    project_page_response,
    quota_status_response,
    registered_project_page_response,
)
from osamanager.application.statuses import (
    REGISTERED_PROJECT_STATE_ACTIVE,
    RegisteredProjectStateFilter,
)
from osamanager.constants import APPLICATION_LABEL, MANAGED_ANNOTATION
from osamanager.domain.errors import ConflictError
from osamanager.domain.naming import is_generated_project_name
from osamanager.domain.scope import ensure_managed_project_in_scope

DEFAULT_PAGE_SIZE = 100
MAX_PAGE_SIZE = 500


class ApplicationService:
    """Coordinate synchronous API reads and asynchronous operation enqueueing."""

    def __init__(
        self,
        repository: ApplicationRepository,
        task_dispatcher: TaskDispatcher,
        openshift_gateway: OpenShiftGateway,
        mutation_guard: ApplicationMutationGuard | None = None,
    ) -> None:
        """Create a service using explicit persistence and task queue ports."""

        self._repository = repository
        self._task_dispatcher = task_dispatcher
        self._openshift_gateway = openshift_gateway
        self._mutation_guard = mutation_guard or NoopApplicationMutationGuard()

    def create_application(self, payload: ApplicationCreate) -> OperationRunResponse:
        """Queue application creation and first reconciliation."""

        return self._enqueue_operation(
            payload.name,
            APPLICATION_CREATE,
            {
                "env": payload.env,
                "displayName": payload.display_name,
                "quota": {"hard": dict(payload.quota.hard)},
            },
            validate=lambda: self._ensure_application_absent(payload.name),
        )

    def list_applications(
        self,
        *,
        status: str | None = None,
        limit: int = DEFAULT_PAGE_SIZE,
        skip: int = 0,
    ) -> list[ApplicationResponse]:
        """Return applications sorted by name, filtered, and offset-paginated."""

        bounded_limit = min(max(limit, 1), MAX_PAGE_SIZE)
        bounded_skip = max(skip, 0)
        return [
            application_response(record)
            for record in self._repository.list_applications(
                status=status,
                limit=bounded_limit,
                skip=bounded_skip,
            )
        ]

    def get_application(self, name: str) -> ApplicationResponse:
        """Return one application or raise a domain not-found error."""

        return application_response(self._repository.get_application(name))

    def update_quota(self, name: str, payload: QuotaUpdate) -> OperationRunResponse:
        """Queue replacement of an application's hard quota."""

        return self._enqueue_operation(
            name,
            APPLICATION_UPDATE_QUOTA,
            {"hard": dict(payload.hard)},
            validate=lambda: self._repository.get_application(name),
        )

    def get_quota_status(self, name: str) -> ApplicationQuotaStatusResponse:
        """Return live aggregate ClusterResourceQuota consumption for an application."""

        application = self._repository.get_application(name)
        usage = self._openshift_gateway.read_cluster_resource_quota_status(application.name)
        return quota_status_response(application_name=application.name, usage=usage)

    def list_projects(
        self,
        name: str,
        *,
        limit: int = DEFAULT_PAGE_SIZE,
        cursor: str | None = None,
    ) -> ApplicationProjectPage:
        """Return active projects attached to an application using cursor pagination."""

        bounded_limit = min(max(limit, 1), MAX_PAGE_SIZE)
        page = self._repository.list_application_projects(
            name,
            limit=bounded_limit,
            cursor=cursor,
        )
        return project_page_response(page)

    def list_registered_projects(
        self,
        *,
        state: RegisteredProjectStateFilter = REGISTERED_PROJECT_STATE_ACTIVE,
        limit: int = DEFAULT_PAGE_SIZE,
        skip: int = 0,
    ) -> RegisteredProjectPage:
        """Return database-registered projects using offset pagination."""

        bounded_limit = min(max(limit, 1), MAX_PAGE_SIZE)
        bounded_skip = max(skip, 0)
        items = self._repository.list_registered_projects(
            limit=bounded_limit,
            skip=bounded_skip,
            state=state,
        )
        return registered_project_page_response(
            items,
            limit=bounded_limit,
            skip=bounded_skip,
        )

    def list_unmanaged_projects(self) -> ProblematicProjectsResponse:
        """Return generated OpenShift projects with at least one management problem."""

        cluster_projects = sorted(
            (
                project
                for project in self._openshift_gateway.list_projects()
                if is_generated_project_name(project.name)
            ),
            key=lambda project: project.name,
        )
        project_names = [project.name for project in cluster_projects]
        attachments = {
            attachment.project_name: attachment
            for attachment in self._repository.list_active_project_attachments_by_names(
                project_names
            )
        }
        items: list[ProblematicProject] = []
        for project in cluster_projects:
            item = _problematic_project(project, attachments.get(project.name))
            if item is not None:
                items.append(item)
        return ProblematicProjectsResponse(count=len(items), items=items)

    def attach_project(self, name: str) -> OperationRunResponse:
        """Queue one generated managed project allocation."""

        return self._enqueue_operation(
            name,
            APPLICATION_ATTACH_PROJECT,
            {},
            validate=lambda: self._repository.get_application(name),
        )

    def detach_project(self, name: str, project_name: str) -> OperationRunResponse:
        """Queue detachment of one active project."""

        return self._enqueue_operation(
            name,
            APPLICATION_DETACH_PROJECT,
            {"project": project_name},
            validate=lambda: ensure_managed_project_in_scope(
                self._repository.get_application_project(name, project_name)
            ),
        )

    def reconcile_application(self, name: str) -> OperationRunResponse:
        """Queue reconciliation for an existing application."""

        return self._enqueue_operation(
            name,
            APPLICATION_RECONCILE,
            {},
            validate=lambda: self._repository.get_application(name),
        )

    def delete_application(self, name: str) -> OperationRunResponse:
        """Queue deletion of an application and its managed external resources."""

        return self._enqueue_operation(
            name,
            APPLICATION_DELETE,
            {},
            validate=lambda: self._repository.get_application(name),
        )

    def get_operation(self, run_id: str) -> OperationRunResponse:
        """Return one queued or completed operation run."""

        return operation_run_response(self._repository.get_operation_run(run_id))

    def _ensure_application_absent(self, name: str) -> None:
        """Reject application creation when the application already exists."""

        if self._repository.application_exists(name):
            message = f"application {name!r} already exists"
            raise ConflictError(message)

    def _enqueue_operation(
        self,
        application_name: str,
        operation: str,
        payload: dict[str, Any],
        *,
        validate: Callable[[], object] | None = None,
    ) -> OperationRunResponse:
        """Persist a queued operation, dispatch it, and return its latest state."""

        run_id = str(uuid4())
        self._mutation_guard.acquire(
            application_name=application_name,
            run_id=run_id,
            operation=operation,
        )
        dispatched = False
        try:
            if validate is not None:
                validate()
            run = self._repository.create_operation_run(
                run_id=run_id,
                application_name=application_name,
                operation=operation,
                payload=payload,
            )
            celery_task_id = self._task_dispatcher.enqueue_operation(operation, run.id)
            dispatched = True
            dispatched_run = self._repository.mark_operation_dispatched(
                run.id,
                celery_task_id=celery_task_id,
            )
            return operation_run_response(dispatched_run)
        except Exception:
            if not dispatched:
                self._mutation_guard.release(
                    application_name=application_name,
                    run_id=run_id,
                    operation=operation,
                )
            raise


def _problematic_project(
    project: ProjectInfo,
    attachment: ActiveProjectAttachment | None,
) -> ProblematicProject | None:
    """Return a diagnostic response item when a generated project has issues."""

    issues: list[ProblematicProjectIssue] = []
    cluster_application_name = project.labels.get(APPLICATION_LABEL)
    managed_annotation = project.annotations.get(MANAGED_ANNOTATION)
    database_application_name = None
    database_managed = None

    if attachment is None:
        issues.append("missingDatabaseAttachment")
    else:
        database_application_name = attachment.application_name
        database_managed = attachment.managed
        if not attachment.managed:
            issues.append("legacyDatabaseAttachment")

    if managed_annotation != "true":
        issues.append("managedAnnotationNotTrue")
    if cluster_application_name is None:
        issues.append("missingApplicationLabel")
    elif attachment is not None and cluster_application_name != attachment.application_name:
        issues.append("conflictingApplicationLabel")

    if not issues:
        return None

    return ProblematicProject(
        name=project.name,
        clusterApplicationName=cluster_application_name,
        databaseApplicationName=database_application_name,
        databaseManaged=database_managed,
        managedAnnotation=managed_annotation,
        issues=issues,
    )
