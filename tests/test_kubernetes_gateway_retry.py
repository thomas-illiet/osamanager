from dataclasses import dataclass, field
from typing import Any, cast

import pytest
from kubernetes.client import ApiException

from osamanager.domain.errors import ConflictError
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError
from osamanager.infrastructure.kubernetes.gateway import KubernetesGateway


def _api_error(status: int, reason: str) -> ApiException:
    """Build a Kubernetes SDK exception for gateway retry tests."""

    return ApiException(status=status, reason=reason)


@dataclass
class FlakyCustomObjectsApi:
    """CustomObjectsApi test double with scripted failures."""

    get_failures: list[ApiException] = field(default_factory=list)
    create_failures: list[ApiException] = field(default_factory=list)
    list_pages: list[dict[str, Any]] = field(default_factory=list)
    get_calls: int = 0
    create_calls: int = 0
    list_calls: list[dict[str, object]] = field(default_factory=list)

    def get_cluster_custom_object(self, **_: object) -> dict[str, Any]:
        """Return a project unless a scripted get failure remains."""

        self.get_calls += 1
        if self.get_failures:
            raise self.get_failures.pop(0)
        return {
            "metadata": {
                "name": "ns00000001",
                "labels": {"app": "billing"},
                "annotations": {},
            },
        }

    def create_cluster_custom_object(self, **kwargs: object) -> dict[str, Any]:
        """Return the submitted body unless a scripted create failure remains."""

        self.create_calls += 1
        if self.create_failures:
            raise self.create_failures.pop(0)
        body = kwargs.get("body")
        return cast("dict[str, Any]", body) if isinstance(body, dict) else {}

    def list_cluster_custom_object(self, **kwargs: object) -> dict[str, Any]:
        """Return scripted project list pages."""

        self.list_calls.append(kwargs)
        if self.list_pages:
            return self.list_pages.pop(0)
        return {"metadata": {}, "items": []}


@dataclass
class FakeRbacAuthorizationApi:
    """RBAC API test double with in-memory ClusterRoles and RoleBindings."""

    cluster_roles: dict[str, dict[str, Any]] = field(default_factory=dict)
    role_bindings: dict[tuple[str, str], dict[str, Any]] = field(default_factory=dict)
    cluster_role_read_calls: int = 0
    cluster_role_create_calls: int = 0
    cluster_role_patch_calls: int = 0
    read_calls: int = 0
    create_calls: int = 0
    patch_calls: int = 0

    def read_cluster_role(self, **kwargs: object) -> dict[str, Any]:
        """Return a ClusterRole or raise a Kubernetes not-found error."""

        self.cluster_role_read_calls += 1
        name = str(kwargs.get("name") or "")
        if name not in self.cluster_roles:
            raise _api_error(404, "Not Found")
        return self.cluster_roles[name]

    def create_cluster_role(self, **kwargs: object) -> dict[str, Any]:
        """Store and return a submitted ClusterRole body."""

        self.cluster_role_create_calls += 1
        body = kwargs.get("body")
        cluster_role = cast("dict[str, Any]", body) if isinstance(body, dict) else {}
        name = _resource_name(cluster_role)
        self.cluster_roles[name] = cluster_role
        return cluster_role

    def patch_cluster_role(self, **kwargs: object) -> dict[str, Any]:
        """Patch and return an existing ClusterRole body."""

        self.cluster_role_patch_calls += 1
        body = kwargs.get("body")
        cluster_role = cast("dict[str, Any]", body) if isinstance(body, dict) else {}
        name = str(kwargs.get("name") or "")
        self.cluster_roles[name] = cluster_role
        return cluster_role

    def read_namespaced_role_binding(self, **kwargs: object) -> dict[str, Any]:
        """Return a RoleBinding or raise a Kubernetes not-found error."""

        self.read_calls += 1
        key = _role_binding_key(kwargs)
        if key not in self.role_bindings:
            raise _api_error(404, "Not Found")
        return self.role_bindings[key]

    def create_namespaced_role_binding(self, **kwargs: object) -> dict[str, Any]:
        """Store and return a submitted RoleBinding body."""

        self.create_calls += 1
        body = kwargs.get("body")
        role_binding = cast("dict[str, Any]", body) if isinstance(body, dict) else {}
        key = _role_binding_key_from_body(str(kwargs.get("namespace") or ""), role_binding)
        self.role_bindings[key] = role_binding
        return role_binding

    def patch_namespaced_role_binding(self, **kwargs: object) -> dict[str, Any]:
        """Patch and return an existing RoleBinding body."""

        self.patch_calls += 1
        body = kwargs.get("body")
        role_binding = cast("dict[str, Any]", body) if isinstance(body, dict) else {}
        key = _role_binding_key(kwargs)
        self.role_bindings[key] = role_binding
        return role_binding


def _gateway(
    custom_api: FlakyCustomObjectsApi,
    rbac_api: FakeRbacAuthorizationApi | None = None,
    *,
    retry_attempts: int,
    retry_backoff_seconds: float,
) -> KubernetesGateway:
    """Build a KubernetesGateway with typed test doubles."""

    return KubernetesGateway(
        cast("Any", custom_api),
        rbac_authorization_api=cast("Any", rbac_api),
        retry_attempts=retry_attempts,
        retry_backoff_seconds=retry_backoff_seconds,
    )


def _role_binding_key(kwargs: dict[str, object]) -> tuple[str, str]:
    """Return the namespace/name key from RBAC API kwargs."""

    return (str(kwargs.get("namespace") or ""), str(kwargs.get("name") or ""))


def _role_binding_key_from_body(namespace: str, body: dict[str, Any]) -> tuple[str, str]:
    """Return the namespace/name key from a RoleBinding body."""

    return (namespace, _resource_name(body))


def _resource_name(body: dict[str, Any]) -> str:
    """Return metadata.name from a Kubernetes test body."""

    metadata = body.get("metadata")
    name = metadata.get("name") if isinstance(metadata, dict) else ""
    return str(name or "")


def test_read_project_retries_transient_kubernetes_failures() -> None:
    """Verify transient Kubernetes read failures are retried before success."""

    custom_api = FlakyCustomObjectsApi(
        get_failures=[
            _api_error(503, "Service Unavailable"),
            _api_error(429, "Too Many Requests"),
        ],
    )
    gateway = _gateway(
        custom_api,
        retry_attempts=3,
        retry_backoff_seconds=0,
    )

    project = gateway.read_project_info("ns00000001")

    assert custom_api.get_calls == 3
    assert project.name == "ns00000001"
    assert project.labels == {"app": "billing"}


def test_create_quota_retries_transient_kubernetes_failures() -> None:
    """Verify transient Kubernetes create failures are retried before success."""

    custom_api = FlakyCustomObjectsApi(
        create_failures=[
            _api_error(500, "Internal Server Error"),
            _api_error(504, "Gateway Timeout"),
        ],
    )
    gateway = _gateway(
        custom_api,
        retry_attempts=3,
        retry_backoff_seconds=0,
    )

    body = gateway.create_cluster_resource_quota({"metadata": {"name": "app-billing"}})

    assert custom_api.create_calls == 3
    assert body == {"metadata": {"name": "app-billing"}}


def test_gateway_lists_projects_across_kubernetes_pages() -> None:
    """Verify project listing follows Kubernetes continue tokens."""

    custom_api = FlakyCustomObjectsApi(
        list_pages=[
            {
                "metadata": {"continue": "next-page"},
                "items": [
                    {
                        "metadata": {
                            "name": "ns00000001",
                            "labels": {"osamanager.io/application": "billing"},
                            "annotations": {"osamanager.io/managed": "true"},
                        },
                    },
                ],
            },
            {
                "metadata": {},
                "items": [
                    {
                        "metadata": {
                            "name": "legacy-project",
                            "labels": {},
                            "annotations": {},
                        },
                    },
                ],
            },
        ],
    )
    gateway = _gateway(
        custom_api,
        retry_attempts=3,
        retry_backoff_seconds=0,
    )

    projects = gateway.list_projects()

    assert [project.name for project in projects] == ["ns00000001", "legacy-project"]
    assert projects[0].labels == {"osamanager.io/application": "billing"}
    assert projects[0].annotations == {"osamanager.io/managed": "true"}
    assert custom_api.list_calls[0]["limit"] == 500
    assert "_continue" not in custom_api.list_calls[0]
    assert custom_api.list_calls[1]["_continue"] == "next-page"


def test_gateway_creates_or_patches_project_admin_role_binding() -> None:
    """Verify project administrator RoleBindings are created then patched."""

    custom_api = FlakyCustomObjectsApi()
    rbac_api = FakeRbacAuthorizationApi()
    gateway = _gateway(
        custom_api,
        rbac_api,
        retry_attempts=3,
        retry_backoff_seconds=0,
    )

    gateway.ensure_project_admin_role_binding("ns00000001", "billing")
    gateway.ensure_project_admin_role_binding("ns00000001", "billing")

    key = ("ns00000001", "app-billing-admins-namespace-admin")
    assert rbac_api.read_calls == 2
    assert rbac_api.create_calls == 1
    assert rbac_api.patch_calls == 1
    assert rbac_api.role_bindings[key]["subjects"][0]["name"] == "app-billing-admins"
    assert rbac_api.role_bindings[key]["roleRef"]["name"] == "app-billing-namespace-admin"


def test_gateway_creates_or_patches_project_admin_cluster_role() -> None:
    """Verify application administrator ClusterRoles are created then patched."""

    custom_api = FlakyCustomObjectsApi()
    rbac_api = FakeRbacAuthorizationApi()
    gateway = _gateway(
        custom_api,
        rbac_api,
        retry_attempts=3,
        retry_backoff_seconds=0,
    )

    gateway.ensure_project_admin_cluster_role("billing")
    gateway.ensure_project_admin_cluster_role("billing")

    assert rbac_api.cluster_role_read_calls == 2
    assert rbac_api.cluster_role_create_calls == 1
    assert rbac_api.cluster_role_patch_calls == 1
    cluster_role = rbac_api.cluster_roles["app-billing-namespace-admin"]
    assert cluster_role["metadata"]["labels"] == {"osamanager.io/application": "billing"}
    assert cluster_role["rules"][0]["resources"] == ["pods"]


def test_gateway_does_not_retry_non_transient_kubernetes_errors() -> None:
    """Verify semantic Kubernetes failures are surfaced immediately."""

    custom_api = FlakyCustomObjectsApi(get_failures=[_api_error(404, "Not Found")])
    gateway = _gateway(
        custom_api,
        retry_attempts=5,
        retry_backoff_seconds=0,
    )

    with pytest.raises(KubernetesApiError) as error:
        gateway.read_project_info("ns-missing")

    assert custom_api.get_calls == 1
    assert error.value.is_not_found


def test_gateway_rejects_out_of_scope_project_before_kubernetes_call() -> None:
    """Verify project scope failures do not reach the Kubernetes API."""

    custom_api = FlakyCustomObjectsApi()
    gateway = _gateway(
        custom_api,
        retry_attempts=3,
        retry_backoff_seconds=0,
    )

    with pytest.raises(ConflictError, match="outside OSAManager scope"):
        gateway.read_project_info("billing-prod")

    assert custom_api.get_calls == 0


def test_gateway_rejects_out_of_scope_quota_before_kubernetes_call() -> None:
    """Verify ClusterResourceQuota scope failures do not reach the Kubernetes API."""

    custom_api = FlakyCustomObjectsApi()
    gateway = _gateway(
        custom_api,
        retry_attempts=3,
        retry_backoff_seconds=0,
    )

    with pytest.raises(ConflictError, match="outside OSAManager scope"):
        gateway.create_cluster_resource_quota({"metadata": {"name": "osa-billing"}})

    assert custom_api.create_calls == 0


def test_gateway_reports_transient_failure_after_retry_budget_is_exhausted() -> None:
    """Verify exhausted retry budgets become normalized Kubernetes errors."""

    custom_api = FlakyCustomObjectsApi(
        get_failures=[
            _api_error(503, "Service Unavailable"),
            _api_error(503, "Service Unavailable"),
            _api_error(503, "Service Unavailable"),
        ],
    )
    gateway = _gateway(
        custom_api,
        retry_attempts=3,
        retry_backoff_seconds=0,
    )

    with pytest.raises(KubernetesApiError) as error:
        gateway.read_project_info("ns00000001")

    assert custom_api.get_calls == 3
    assert error.value.status_code == 503
