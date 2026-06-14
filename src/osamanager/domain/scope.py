from osamanager.application.models import ApplicationProject
from osamanager.constants import CLUSTER_RESOURCE_QUOTA_PREFIX, PROJECT_NAME_PREFIX
from osamanager.domain.errors import ConflictError


def ensure_project_name_in_scope(name: str) -> None:
    """Reject OpenShift project names outside OSAManager's fixed scope."""

    if name.startswith(PROJECT_NAME_PREFIX):
        return

    message = (
        f"project {name!r} is outside OSAManager scope; expected prefix {PROJECT_NAME_PREFIX!r}"
    )
    raise ConflictError(message)


def ensure_cluster_resource_quota_name_in_scope(name: str) -> None:
    """Reject ClusterResourceQuota names outside OSAManager's fixed scope."""

    if name.startswith(CLUSTER_RESOURCE_QUOTA_PREFIX):
        return

    message = (
        f"ClusterResourceQuota {name!r} is outside OSAManager scope; "
        f"expected prefix {CLUSTER_RESOURCE_QUOTA_PREFIX!r}"
    )
    raise ConflictError(message)


def ensure_managed_project_in_scope(project: ApplicationProject) -> None:
    """Reject legacy or out-of-scope project attachments before cluster mutation."""

    if project.managed:
        ensure_project_name_in_scope(project.name)
        return

    message = (
        f"legacy external project {project.name!r} is not supported; "
        "only OSAManager-managed projects are allowed"
    )
    raise ConflictError(message)
