from typing import Final, Literal

ApplicationStatus = Literal["Pending", "Ready", "Failed"]
OperationStatus = Literal["queued", "running", "succeeded", "failed"]
ProjectState = Literal["active", "detached"]
RegisteredProjectState = Literal["active", "deleted"]
RegisteredProjectStateFilter = Literal["active", "deleted", "all"]

APPLICATION_STATUS_PENDING: Final = "Pending"
APPLICATION_STATUS_READY: Final = "Ready"
APPLICATION_STATUS_FAILED: Final = "Failed"

OPERATION_STATUS_QUEUED: Final = "queued"
OPERATION_STATUS_RUNNING: Final = "running"
OPERATION_STATUS_SUCCEEDED: Final = "succeeded"
OPERATION_STATUS_FAILED: Final = "failed"

PROJECT_STATE_ACTIVE: Final = "active"
PROJECT_STATE_DETACHED: Final = "detached"

REGISTERED_PROJECT_STATE_ACTIVE: Final = "active"
REGISTERED_PROJECT_STATE_DELETED: Final = "deleted"
REGISTERED_PROJECT_STATE_ALL: Final = "all"

OPERATION_TERMINAL_STATUSES: Final = frozenset(
    {OPERATION_STATUS_SUCCEEDED, OPERATION_STATUS_FAILED}
)
_OPERATION_TRANSITIONS: Final = {
    OPERATION_STATUS_QUEUED: frozenset({OPERATION_STATUS_RUNNING, OPERATION_STATUS_FAILED}),
    OPERATION_STATUS_RUNNING: OPERATION_TERMINAL_STATUSES,
}


def operation_transition_allowed(current: str, next_status: str) -> bool:
    """Return whether one operation status transition is valid."""

    return next_status in _OPERATION_TRANSITIONS.get(current, frozenset())
