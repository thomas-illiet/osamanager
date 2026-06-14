from types import MappingProxyType

from osamanager.application.operations import (
    APPLICATION_ATTACH_PROJECT,
    APPLICATION_CREATE,
    APPLICATION_DELETE,
    APPLICATION_DETACH_PROJECT,
    APPLICATION_RECONCILE,
    APPLICATION_UPDATE_QUOTA,
)

CREATE_APPLICATION_TASK = "osamanager.application.create"
UPDATE_QUOTA_TASK = "osamanager.application.update_quota"
CREATE_PROJECT_TASK = "osamanager.project.create"
DELETE_PROJECT_TASK = "osamanager.project.delete"
RECONCILE_APPLICATION_TASK = "osamanager.application.reconcile"
DELETE_APPLICATION_TASK = "osamanager.application.delete"

TASK_NAME_BY_OPERATION = MappingProxyType(
    {
        APPLICATION_CREATE: CREATE_APPLICATION_TASK,
        APPLICATION_UPDATE_QUOTA: UPDATE_QUOTA_TASK,
        APPLICATION_ATTACH_PROJECT: CREATE_PROJECT_TASK,
        APPLICATION_DETACH_PROJECT: DELETE_PROJECT_TASK,
        APPLICATION_RECONCILE: RECONCILE_APPLICATION_TASK,
        APPLICATION_DELETE: DELETE_APPLICATION_TASK,
    },
)


def task_name_for_operation(operation: str) -> str:
    """Return the dedicated Celery task name for an operation."""

    try:
        return TASK_NAME_BY_OPERATION[operation]
    except KeyError as error:
        message = f"unsupported operation {operation!r}"
        raise ValueError(message) from error
