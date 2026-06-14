from collections.abc import Callable, Mapping
from time import sleep
from typing import Any, TypeVar, cast

from kubernetes import client, config
from kubernetes.client import ApiException

from osamanager.application.ports import ProjectInfo, QuotaUsage
from osamanager.constants import (
    CLUSTER_RESOURCE_QUOTA_PLURAL,
    OPENSHIFT_PROJECT_GROUP,
    OPENSHIFT_PROJECT_PLURAL,
    OPENSHIFT_PROJECT_VERSION,
    OPENSHIFT_QUOTA_GROUP,
    OPENSHIFT_QUOTA_VERSION,
)
from osamanager.domain.naming import (
    application_admin_cluster_role_name,
    cluster_resource_quota_name,
    project_admin_role_binding_name,
)
from osamanager.domain.scope import (
    ensure_cluster_resource_quota_name_in_scope,
    ensure_project_name_in_scope,
)
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError, raise_kubernetes_error
from osamanager.infrastructure.kubernetes.resources import (
    as_dict,
    cluster_resource_quota_body,
    project_admin_cluster_role_body,
    project_admin_role_binding_body,
    project_body,
)
from osamanager.settings import Settings

KUBERNETES_RETRYABLE_STATUS_CODES = {0, 408, 429}
KUBERNETES_SERVER_ERROR_MIN = 500
KUBERNETES_SERVER_ERROR_MAX = 599
DEFAULT_RETRY_ATTEMPTS = 3
DEFAULT_RETRY_BACKOFF_SECONDS = 0.2
PROJECT_LIST_PAGE_SIZE = 500
RetryResult = TypeVar("RetryResult")


class KubernetesGateway:
    """Kubernetes SDK adapter implementing the application cluster gateway port."""

    def __init__(
        self,
        custom_objects_api: client.CustomObjectsApi,
        rbac_authorization_api: client.RbacAuthorizationV1Api | None = None,
        *,
        retry_attempts: int = DEFAULT_RETRY_ATTEMPTS,
        retry_backoff_seconds: float = DEFAULT_RETRY_BACKOFF_SECONDS,
    ) -> None:
        """Create a gateway from an initialized Kubernetes custom objects client."""

        self._custom = custom_objects_api
        self._rbac = rbac_authorization_api or client.RbacAuthorizationV1Api()
        self._retry_attempts = max(retry_attempts, 1)
        self._retry_backoff_seconds = max(retry_backoff_seconds, 0)

    @classmethod
    def from_kube_config(cls, settings: Settings) -> KubernetesGateway:
        """Load kubeconfig settings and create a gateway for the selected context."""

        config.load_kube_config(config_file=settings.kubeconfig, context=settings.kube_context)
        return cls(
            custom_objects_api=client.CustomObjectsApi(),
            rbac_authorization_api=client.RbacAuthorizationV1Api(),
            retry_attempts=settings.kubernetes_retry_attempts,
            retry_backoff_seconds=settings.kubernetes_retry_backoff_seconds,
        )

    def read_project_info(self, name: str) -> ProjectInfo:
        """Read project metadata needed by ownership and allocation rules."""

        ensure_project_name_in_scope(name)
        project = self._with_retry(
            self._custom.get_cluster_custom_object,
            group=OPENSHIFT_PROJECT_GROUP,
            version=OPENSHIFT_PROJECT_VERSION,
            plural=OPENSHIFT_PROJECT_PLURAL,
            name=name,
        )

        return _project_info_from_resource(as_dict(project), fallback_name=name)

    def list_projects(self) -> list[ProjectInfo]:
        """List all OpenShift Projects using Kubernetes server-side pages."""

        projects: list[ProjectInfo] = []
        continue_token: str | None = None
        while True:
            kwargs: dict[str, object] = {
                "group": OPENSHIFT_PROJECT_GROUP,
                "version": OPENSHIFT_PROJECT_VERSION,
                "plural": OPENSHIFT_PROJECT_PLURAL,
                "limit": PROJECT_LIST_PAGE_SIZE,
            }
            if continue_token is not None:
                kwargs["_continue"] = continue_token

            page = as_dict(self._with_retry(self._custom.list_cluster_custom_object, **kwargs))
            items = page.get("items")
            if isinstance(items, list):
                projects.extend(_project_info_from_resource(as_dict(item)) for item in items)

            metadata = _mapping(page.get("metadata"))
            continue_token = str(metadata.get("continue") or "")
            if not continue_token:
                return projects

    def check_projects_api(self) -> None:
        """Verify the OpenShift Project API can be reached with a lightweight list."""

        self._with_retry(
            self._custom.list_cluster_custom_object,
            group=OPENSHIFT_PROJECT_GROUP,
            version=OPENSHIFT_PROJECT_VERSION,
            plural=OPENSHIFT_PROJECT_PLURAL,
            limit=1,
        )

    def check_cluster_resource_quotas_api(self) -> None:
        """Verify the OpenShift ClusterResourceQuota API is reachable."""

        self._with_retry(
            self._custom.list_cluster_custom_object,
            group=OPENSHIFT_QUOTA_GROUP,
            version=OPENSHIFT_QUOTA_VERSION,
            plural=CLUSTER_RESOURCE_QUOTA_PLURAL,
            limit=1,
        )

    def check_rbac_api(self) -> None:
        """Verify the Kubernetes RBAC API discovery endpoint is reachable."""

        self._with_retry(self._rbac.get_api_resources)

    def create_project(
        self,
        name: str,
        *,
        labels: Mapping[str, str],
        annotations: Mapping[str, str],
    ) -> None:
        """Create an OpenShift project with labels and annotations."""

        ensure_project_name_in_scope(name)
        body = project_body(name, labels, annotations)
        self._with_retry(
            self._custom.create_cluster_custom_object,
            group=OPENSHIFT_PROJECT_GROUP,
            version=OPENSHIFT_PROJECT_VERSION,
            plural=OPENSHIFT_PROJECT_PLURAL,
            body=body,
        )

    def patch_project_metadata(
        self,
        name: str,
        *,
        labels: Mapping[str, str | None],
        annotations: Mapping[str, str | None],
    ) -> None:
        """Patch project labels and annotations through the OpenShift Project API."""

        ensure_project_name_in_scope(name)
        body = {
            "metadata": {
                "labels": dict(labels),
                "annotations": dict(annotations),
            },
        }
        self._with_retry(
            self._custom.patch_cluster_custom_object,
            group=OPENSHIFT_PROJECT_GROUP,
            version=OPENSHIFT_PROJECT_VERSION,
            plural=OPENSHIFT_PROJECT_PLURAL,
            name=name,
            body=body,
        )

    def delete_project(self, name: str) -> None:
        """Delete an OpenShift project by name."""

        ensure_project_name_in_scope(name)
        self._with_retry(
            self._custom.delete_cluster_custom_object,
            group=OPENSHIFT_PROJECT_GROUP,
            version=OPENSHIFT_PROJECT_VERSION,
            plural=OPENSHIFT_PROJECT_PLURAL,
            name=name,
        )

    def ensure_project_admin_cluster_role(self, application_name: str) -> None:
        """Create or update the ClusterRole for one application's administrators."""

        name = application_admin_cluster_role_name(application_name)
        body = project_admin_cluster_role_body(application_name)
        try:
            self.get_project_admin_cluster_role(application_name)
        except KubernetesApiError as error:
            if not error.is_not_found:
                raise
            self.create_project_admin_cluster_role(body)
            return

        self.patch_project_admin_cluster_role(name, body)

    def get_project_admin_cluster_role(self, application_name: str) -> dict[str, Any]:
        """Read the ClusterRole for one application's administrators."""

        result = self._with_retry(
            self._rbac.read_cluster_role,
            name=application_admin_cluster_role_name(application_name),
        )
        return as_dict(result)

    def create_project_admin_cluster_role(self, body: dict[str, Any]) -> dict[str, Any]:
        """Create the ClusterRole for one application's administrators."""

        result = self._with_retry(
            self._rbac.create_cluster_role,
            body=body,
        )
        return as_dict(result)

    def patch_project_admin_cluster_role(
        self,
        name: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        """Patch the ClusterRole for one application's administrators."""

        result = self._with_retry(
            self._rbac.patch_cluster_role,
            name=name,
            body=body,
        )
        return as_dict(result)

    def delete_project_admin_cluster_role(self, application_name: str) -> None:
        """Delete the ClusterRole for one application's administrators."""

        self._with_retry(
            self._rbac.delete_cluster_role,
            name=application_admin_cluster_role_name(application_name),
        )

    def ensure_project_admin_role_binding(self, project_name: str, application_name: str) -> None:
        """Create or update the namespace RoleBinding for application administrators."""

        ensure_project_name_in_scope(project_name)
        name = project_admin_role_binding_name(application_name)
        body = project_admin_role_binding_body(project_name, application_name)
        try:
            self.get_project_admin_role_binding(project_name, application_name)
        except KubernetesApiError as error:
            if not error.is_not_found:
                raise
            self.create_project_admin_role_binding(project_name, body)
            return

        self.patch_project_admin_role_binding(project_name, name, body)

    def get_project_admin_role_binding(
        self,
        project_name: str,
        application_name: str,
    ) -> dict[str, Any]:
        """Read the namespace RoleBinding for application administrators."""

        ensure_project_name_in_scope(project_name)
        result = self._with_retry(
            self._rbac.read_namespaced_role_binding,
            name=project_admin_role_binding_name(application_name),
            namespace=project_name,
        )
        return as_dict(result)

    def create_project_admin_role_binding(
        self,
        project_name: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        """Create a namespace RoleBinding for application administrators."""

        ensure_project_name_in_scope(project_name)
        result = self._with_retry(
            self._rbac.create_namespaced_role_binding,
            namespace=project_name,
            body=body,
        )
        return as_dict(result)

    def patch_project_admin_role_binding(
        self,
        project_name: str,
        name: str,
        body: dict[str, Any],
    ) -> dict[str, Any]:
        """Patch a namespace RoleBinding for application administrators."""

        ensure_project_name_in_scope(project_name)
        result = self._with_retry(
            self._rbac.patch_namespaced_role_binding,
            name=name,
            namespace=project_name,
            body=body,
        )
        return as_dict(result)

    def delete_project_admin_role_binding(self, project_name: str, application_name: str) -> None:
        """Delete the namespace RoleBinding for application administrators."""

        ensure_project_name_in_scope(project_name)
        self._with_retry(
            self._rbac.delete_namespaced_role_binding,
            name=project_admin_role_binding_name(application_name),
            namespace=project_name,
        )

    def ensure_cluster_resource_quota(
        self,
        application_name: str,
        hard: Mapping[str, str],
    ) -> None:
        """Create or update the ClusterResourceQuota associated with an application."""

        name = cluster_resource_quota_name(application_name)
        body = cluster_resource_quota_body(application_name, hard)
        try:
            self.get_cluster_resource_quota(name)
        except KubernetesApiError as error:
            if not error.is_not_found:
                raise
            self.create_cluster_resource_quota(body)
            return

        self.patch_cluster_resource_quota(name, body)

    def read_cluster_resource_quota_status(self, application_name: str) -> QuotaUsage:
        """Read aggregate hard limits and usage from an application's ClusterResourceQuota."""

        quota = self.get_cluster_resource_quota(cluster_resource_quota_name(application_name))
        status = _mapping(quota.get("status"))
        total = _mapping(status.get("total"))
        hard = _string_mapping(total.get("hard"))
        if not hard:
            spec = _mapping(quota.get("spec"))
            quota_spec = _mapping(spec.get("quota"))
            hard = _string_mapping(quota_spec.get("hard"))
        return QuotaUsage(
            hard=hard,
            used=_string_mapping(total.get("used")),
        )

    def get_cluster_resource_quota(self, name: str) -> dict[str, Any]:
        """Read one OpenShift ClusterResourceQuota custom resource."""

        ensure_cluster_resource_quota_name_in_scope(name)
        result = self._with_retry(
            self._custom.get_cluster_custom_object,
            group=OPENSHIFT_QUOTA_GROUP,
            version=OPENSHIFT_QUOTA_VERSION,
            plural=CLUSTER_RESOURCE_QUOTA_PLURAL,
            name=name,
        )
        return as_dict(result)

    def create_cluster_resource_quota(self, body: dict[str, Any]) -> dict[str, Any]:
        """Create an OpenShift ClusterResourceQuota custom resource."""

        ensure_cluster_resource_quota_name_in_scope(_metadata_name(body))
        result = self._with_retry(
            self._custom.create_cluster_custom_object,
            group=OPENSHIFT_QUOTA_GROUP,
            version=OPENSHIFT_QUOTA_VERSION,
            plural=CLUSTER_RESOURCE_QUOTA_PLURAL,
            body=body,
        )
        return as_dict(result)

    def patch_cluster_resource_quota(self, name: str, body: dict[str, Any]) -> dict[str, Any]:
        """Patch an OpenShift ClusterResourceQuota custom resource."""

        ensure_cluster_resource_quota_name_in_scope(name)
        ensure_cluster_resource_quota_name_in_scope(_metadata_name(body))
        result = self._with_retry(
            self._custom.patch_cluster_custom_object,
            group=OPENSHIFT_QUOTA_GROUP,
            version=OPENSHIFT_QUOTA_VERSION,
            plural=CLUSTER_RESOURCE_QUOTA_PLURAL,
            name=name,
            body=body,
        )
        return as_dict(result)

    def delete_cluster_resource_quota(self, name: str) -> None:
        """Delete an OpenShift ClusterResourceQuota custom resource."""

        ensure_cluster_resource_quota_name_in_scope(name)
        self._with_retry(
            self._custom.delete_cluster_custom_object,
            group=OPENSHIFT_QUOTA_GROUP,
            version=OPENSHIFT_QUOTA_VERSION,
            plural=CLUSTER_RESOURCE_QUOTA_PLURAL,
            name=name,
        )

    def _with_retry(
        self,
        call: Callable[..., RetryResult],
        **kwargs: object,
    ) -> RetryResult:
        """Retry transient Kubernetes SDK failures before normalizing the error."""

        attempt = 1
        while True:
            try:
                return call(**kwargs)
            except ApiException as error:
                if attempt >= self._retry_attempts or not _is_retryable_api_error(error):
                    raise_kubernetes_error(error)
                sleep(self._retry_backoff_seconds * attempt)
                attempt += 1


def _is_retryable_api_error(error: ApiException) -> bool:
    """Return whether a Kubernetes SDK error is likely transient."""

    status = error.status or 0
    return (
        status in KUBERNETES_RETRYABLE_STATUS_CODES
        or KUBERNETES_SERVER_ERROR_MIN <= status <= KUBERNETES_SERVER_ERROR_MAX
    )


def _mapping(value: object) -> Mapping[str, Any]:
    """Return mapping-like Kubernetes fields as a read-only Mapping view."""

    if isinstance(value, Mapping):
        return cast("Mapping[str, Any]", value)
    return {}


def _string_mapping(value: object) -> dict[str, str]:
    """Normalize Kubernetes quantity mappings into JSON-ready string dictionaries."""

    if not isinstance(value, Mapping):
        return {}
    return {str(key): str(quantity) for key, quantity in value.items()}


def _project_info_from_resource(
    project: Mapping[str, Any],
    *,
    fallback_name: str = "",
) -> ProjectInfo:
    """Convert an OpenShift Project resource into public metadata."""

    metadata = _mapping(project.get("metadata"))
    return ProjectInfo(
        name=str(metadata.get("name") or fallback_name),
        labels=_string_mapping(metadata.get("labels")),
        annotations=_string_mapping(metadata.get("annotations")),
    )


def _metadata_name(body: Mapping[str, Any]) -> str:
    """Return a Kubernetes resource metadata.name value from a request body."""

    metadata = _mapping(body.get("metadata"))
    return str(metadata.get("name") or "")
