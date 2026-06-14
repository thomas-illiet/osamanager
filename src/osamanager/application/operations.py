from typing import Literal

from osamanager.application.ports import OperationRun

APPLICATION_CREATE = "application.create"
APPLICATION_UPDATE_QUOTA = "application.update_quota"
APPLICATION_ATTACH_PROJECT = "application.attach_project"
APPLICATION_DETACH_PROJECT = "application.detach_project"
APPLICATION_RECONCILE = "application.reconcile"
APPLICATION_DELETE = "application.delete"

OperationName = Literal[
    "application.create",
    "application.update_quota",
    "application.attach_project",
    "application.detach_project",
    "application.reconcile",
    "application.delete",
]


def active_operation_conflict_message(
    application_name: str,
    run: OperationRun | None = None,
    *,
    run_id: str | None = None,
    operation: str | None = None,
) -> str:
    """Return the public conflict message for an active application operation."""

    if run is not None:
        return (
            f"application {application_name!r} already has active operation run {run.id!r} "
            f"({run.operation}) with status {run.status!r}"
        )
    if run_id is not None and operation is not None:
        return (
            f"application {application_name!r} already has active operation run {run_id!r} "
            f"({operation})"
        )
    if run_id is not None:
        return f"application {application_name!r} already has active operation run {run_id!r}"
    return f"application {application_name!r} already has an active queued or running operation"
