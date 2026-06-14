import re

from osamanager.constants import (
    CLUSTER_RESOURCE_QUOTA_PREFIX,
    DNS_LABEL_MAX_LENGTH,
    DNS_LABEL_PATTERN,
    PROJECT_NAME_PREFIX,
    PROJECT_SEQUENCE_DIGITS,
    PROJECT_SEQUENCE_MAX,
)

DNS_LABEL_RE = re.compile(DNS_LABEL_PATTERN)
GENERATED_PROJECT_NAME_RE = re.compile(
    rf"^{re.escape(PROJECT_NAME_PREFIX)}(?P<sequence>\d{{{PROJECT_SEQUENCE_DIGITS}}})$"
)


def cluster_resource_quota_name(application_name: str) -> str:
    """Build the deterministic ClusterResourceQuota name for an application."""

    return f"{CLUSTER_RESOURCE_QUOTA_PREFIX}{application_name}"


def application_admin_group_name(application_name: str) -> str:
    """Build the conventional OpenShift group name for application administrators."""

    return f"app-{application_name}-admins"


def application_admin_cluster_role_name(application_name: str) -> str:
    """Build the conventional ClusterRole name for application administrators."""

    return f"app-{application_name}-namespace-admin"


def project_admin_role_binding_name(application_name: str) -> str:
    """Build the namespace RoleBinding name for application administrators."""

    return f"{application_admin_group_name(application_name)}-namespace-admin"


def generated_project_name(sequence: int) -> str:
    """Build the generated project name from the fixed sequence number."""

    return f"{PROJECT_NAME_PREFIX}{sequence:0{PROJECT_SEQUENCE_DIGITS}d}"


def is_generated_project_name(name: str) -> bool:
    """Return whether a project name matches OSAManager's generated namespace contract."""

    match = GENERATED_PROJECT_NAME_RE.fullmatch(name)
    if match is None:
        return False
    sequence = int(match.group("sequence"))
    return 1 <= sequence <= PROJECT_SEQUENCE_MAX


def validate_generated_project_name_contract() -> None:
    """Validate the built-in generated project name contract at startup/tests."""

    sample = generated_project_name(1)
    if not DNS_LABEL_RE.fullmatch(sample):
        message = "generated project names must be DNS-compatible"
        raise ValueError(message)
    if len(sample) > DNS_LABEL_MAX_LENGTH:
        message = "generated project names must fit within DNS label length limits"
        raise ValueError(message)
