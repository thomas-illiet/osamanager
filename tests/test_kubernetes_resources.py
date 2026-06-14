from osamanager.constants import (
    APPLICATION_LABEL,
    CLUSTER_ROLE_KIND,
    ENVIRONMENT_LABEL,
    KUBERNETES_RBAC_GROUP,
    MANAGED_ANNOTATION,
    OPENSHIFT_DESCRIPTION_ANNOTATION,
    OPENSHIFT_DISPLAY_NAME_ANNOTATION,
    PROJECT_APPLICATION_LABEL,
)
from osamanager.infrastructure.kubernetes.resources import (
    cluster_resource_quota_body,
    project_admin_cluster_role_body,
    project_admin_role_binding_body,
    project_body,
)


def test_cluster_resource_quota_body_targets_application_label() -> None:
    """Verify ClusterResourceQuota bodies target the application label."""

    body = cluster_resource_quota_body("billing", {"pods": "20"})

    assert body["metadata"]["name"] == "app-billing"
    assert body["metadata"]["labels"][APPLICATION_LABEL] == "billing"
    assert body["spec"]["selector"]["labels"]["matchLabels"][APPLICATION_LABEL] == "billing"
    assert body["spec"]["quota"]["hard"] == {"pods": "20"}


def test_project_body_uses_openshift_project_api_and_metadata() -> None:
    """Verify project bodies use OpenShift APIs and metadata."""

    body = project_body(
        "ns00000001",
        labels={
            APPLICATION_LABEL: "billing",
            ENVIRONMENT_LABEL: "prod",
            PROJECT_APPLICATION_LABEL: "billing",
        },
        annotations={
            MANAGED_ANNOTATION: "true",
            OPENSHIFT_DISPLAY_NAME_ANNOTATION: "Billing",
            OPENSHIFT_DESCRIPTION_ANNOTATION: "Managed by OSAManager for application billing.",
        },
    )

    assert body["apiVersion"] == "project.openshift.io/v1"
    assert body["kind"] == "Project"
    assert body["metadata"]["name"] == "ns00000001"
    assert body["metadata"]["labels"][APPLICATION_LABEL] == "billing"
    assert body["metadata"]["labels"][ENVIRONMENT_LABEL] == "prod"
    assert body["metadata"]["labels"][PROJECT_APPLICATION_LABEL] == "billing"
    assert body["metadata"]["annotations"][MANAGED_ANNOTATION] == "true"
    assert body["metadata"]["annotations"][OPENSHIFT_DISPLAY_NAME_ANNOTATION] == "Billing"


def test_project_admin_role_binding_body_targets_application_group() -> None:
    """Verify project admin RoleBinding bodies use the conventional group and role."""

    body = project_admin_role_binding_body("ns00000001", "billing")

    assert body["apiVersion"] == "rbac.authorization.k8s.io/v1"
    assert body["kind"] == "RoleBinding"
    assert body["metadata"]["name"] == "app-billing-admins-namespace-admin"
    assert body["metadata"]["namespace"] == "ns00000001"
    assert body["metadata"]["labels"][APPLICATION_LABEL] == "billing"
    assert body["roleRef"] == {
        "apiGroup": KUBERNETES_RBAC_GROUP,
        "kind": "ClusterRole",
        "name": "app-billing-namespace-admin",
    }
    assert body["subjects"] == [
        {
            "apiGroup": KUBERNETES_RBAC_GROUP,
            "kind": "Group",
            "name": "app-billing-admins",
        },
    ]


def test_project_admin_cluster_role_body_is_application_scoped() -> None:
    """Verify dynamic ClusterRoles are named and labeled per application."""

    body = project_admin_cluster_role_body("billing")

    assert body["apiVersion"] == "rbac.authorization.k8s.io/v1"
    assert body["kind"] == CLUSTER_ROLE_KIND
    assert body["metadata"]["name"] == "app-billing-namespace-admin"
    assert body["metadata"]["labels"][APPLICATION_LABEL] == "billing"
    resources = {resource for rule in body["rules"] for resource in rule["resources"]}
    assert {"pods", "services", "routes"} <= resources
