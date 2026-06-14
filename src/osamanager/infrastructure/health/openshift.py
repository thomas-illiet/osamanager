from collections.abc import Callable
from typing import Protocol

from osamanager.application.models import DependencyHealthCheck
from osamanager.infrastructure.health.common import error, ok, safe_error_message
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError

OPENSHIFT_PROJECTS_CHECK = "openshiftProjects"
OPENSHIFT_QUOTAS_CHECK = "openshiftQuotas"
OPENSHIFT_RBAC_CHECK = "openshiftRbac"


class KubernetesHealthGateway(Protocol):
    """Kubernetes gateway methods used by deep health probes."""

    def check_projects_api(self) -> None:
        """Verify the OpenShift Project API can be reached."""

        ...

    def check_cluster_resource_quotas_api(self) -> None:
        """Verify the OpenShift ClusterResourceQuota API can be reached."""

        ...

    def check_rbac_api(self) -> None:
        """Verify the Kubernetes RBAC API can be reached."""

        ...


def check_openshift(
    kubernetes_gateway_provider: Callable[[], KubernetesHealthGateway],
) -> dict[str, DependencyHealthCheck]:
    """Verify the OpenShift APIs used by OSAManager are reachable."""

    try:
        gateway = kubernetes_gateway_provider()
    except Exception as error_:  # noqa: BLE001
        message = safe_error_message(error_)
        return {
            OPENSHIFT_PROJECTS_CHECK: error(message),
            OPENSHIFT_QUOTAS_CHECK: error(message),
            OPENSHIFT_RBAC_CHECK: error(message),
        }

    return {
        OPENSHIFT_PROJECTS_CHECK: _run_kubernetes_check(gateway.check_projects_api),
        OPENSHIFT_QUOTAS_CHECK: _run_kubernetes_check(
            gateway.check_cluster_resource_quotas_api,
        ),
        OPENSHIFT_RBAC_CHECK: _run_kubernetes_check(gateway.check_rbac_api),
    }


def _run_kubernetes_check(check: Callable[[], None]) -> DependencyHealthCheck:
    """Run one Kubernetes health probe and normalize the result."""

    try:
        check()
    except KubernetesApiError as error_:
        return error(safe_error_message(error_.message))
    except Exception as error_:  # noqa: BLE001
        return error(safe_error_message(error_))
    return ok()
