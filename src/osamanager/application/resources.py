from collections.abc import Sequence
from datetime import UTC, datetime
from typing import cast

from osamanager.application.models import (
    ApplicationProjectPage,
    ApplicationQuotaStatusResponse,
    ApplicationResponse,
    OperationRunResponse,
    QuotaSpec,
    QuotaUsageTotal,
    RegisteredProject,
    RegisteredProjectPage,
)
from osamanager.application.ports import (
    ApplicationRecord,
    OperationRun,
    ProjectPage,
    QuotaUsage,
    RegisteredProjectRecord,
)
from osamanager.application.statuses import (
    PROJECT_STATE_DETACHED,
    REGISTERED_PROJECT_STATE_ACTIVE,
    REGISTERED_PROJECT_STATE_DELETED,
    OperationStatus,
    RegisteredProjectState,
)
from osamanager.domain.naming import cluster_resource_quota_name


def application_response(record: ApplicationRecord) -> ApplicationResponse:
    """Convert a persisted application record into the public API response model."""

    return ApplicationResponse(
        name=record.name,
        env=record.env,
        displayName=record.display_name,
        quota=QuotaSpec(hard=record.quota_hard),
        clusterResourceQuotaName=cluster_resource_quota_name(record.name),
        projectCount=record.project_count,
        status=record.status,
    )


def project_page_response(page: ProjectPage) -> ApplicationProjectPage:
    """Convert a repository project page into the public API response model."""

    return ApplicationProjectPage(items=page.items, nextCursor=page.next_cursor)


def registered_project_page_response(
    items: Sequence[RegisteredProjectRecord],
    *,
    limit: int,
    skip: int,
) -> RegisteredProjectPage:
    """Convert repository registered-project records into the public API model."""

    return RegisteredProjectPage(
        items=[
            RegisteredProject(
                name=item.project_name,
                managed=item.managed,
                applicationName=item.application_name,
                state=_public_project_state(item.state),
            )
            for item in items
        ],
        limit=limit,
        skip=skip,
    )


def quota_status_response(
    *,
    application_name: str,
    usage: QuotaUsage,
) -> ApplicationQuotaStatusResponse:
    """Convert live OpenShift quota usage into the public API response model."""

    return ApplicationQuotaStatusResponse(
        applicationName=application_name,
        clusterResourceQuotaName=cluster_resource_quota_name(application_name),
        total=QuotaUsageTotal(hard=usage.hard, used=usage.used),
    )


def operation_run_response(run: OperationRun) -> OperationRunResponse:
    """Convert an operation run record into the public API response model."""

    return OperationRunResponse(
        id=run.id,
        operation=run.operation,
        applicationName=run.application_name,
        status=cast("OperationStatus", run.status),
        message=run.message,
        result=run.result,
        queuedAt=_format_datetime(run.queued_at),
        startedAt=_format_datetime(run.worker_started_at) if run.worker_started_at else None,
        finishedAt=_format_datetime(run.finished_at) if run.finished_at else None,
    )


def _format_datetime(value: datetime) -> str:
    """Format a datetime as a UTC RFC3339 string."""

    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _public_project_state(database_state: str) -> RegisteredProjectState:
    """Map the database attachment state to the public API vocabulary."""

    if database_state == PROJECT_STATE_DETACHED:
        return REGISTERED_PROJECT_STATE_DELETED
    return REGISTERED_PROJECT_STATE_ACTIVE
