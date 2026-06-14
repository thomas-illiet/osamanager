from collections.abc import Mapping
from typing import Any, cast

from osamanager.constants import (
    APPLICATION_LABEL,
    CLUSTER_RESOURCE_QUOTA_KIND,
    CLUSTER_ROLE_KIND,
    KUBERNETES_RBAC_GROUP,
    KUBERNETES_RBAC_VERSION,
    OPENSHIFT_PROJECT_GROUP,
    OPENSHIFT_PROJECT_KIND,
    OPENSHIFT_PROJECT_VERSION,
    OPENSHIFT_QUOTA_GROUP,
    OPENSHIFT_QUOTA_VERSION,
    ROLE_BINDING_KIND,
)
from osamanager.domain.naming import (
    application_admin_cluster_role_name,
    application_admin_group_name,
    cluster_resource_quota_name,
    project_admin_role_binding_name,
)


def as_dict(value: object) -> dict[str, Any]:
    """Return Kubernetes SDK objects as plain dictionaries."""

    if isinstance(value, dict):
        return cast("dict[str, Any]", value)
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return cast("dict[str, Any]", to_dict())
    return cast("dict[str, Any]", value)


def cluster_resource_quota_body(
    application_name: str,
    hard: Mapping[str, str],
) -> dict[str, Any]:
    """Build an OpenShift ClusterResourceQuota targeting one application label."""

    return {
        "apiVersion": f"{OPENSHIFT_QUOTA_GROUP}/{OPENSHIFT_QUOTA_VERSION}",
        "kind": CLUSTER_RESOURCE_QUOTA_KIND,
        "metadata": {
            "name": cluster_resource_quota_name(application_name),
            "labels": {APPLICATION_LABEL: application_name},
        },
        "spec": {
            "selector": {
                "labels": {
                    "matchLabels": {
                        APPLICATION_LABEL: application_name,
                    },
                },
            },
            "quota": {"hard": dict(hard)},
        },
    }


def project_body(
    name: str,
    labels: Mapping[str, str],
    annotations: Mapping[str, str],
) -> dict[str, Any]:
    """Build an OpenShift Project with the requested metadata."""

    return {
        "apiVersion": f"{OPENSHIFT_PROJECT_GROUP}/{OPENSHIFT_PROJECT_VERSION}",
        "kind": OPENSHIFT_PROJECT_KIND,
        "metadata": {
            "name": name,
            "labels": dict(labels),
            "annotations": dict(annotations),
        },
    }


def project_admin_role_binding_body(project_name: str, application_name: str) -> dict[str, Any]:
    """Build a namespaced RoleBinding for the conventional application admin group."""

    return {
        "apiVersion": f"{KUBERNETES_RBAC_GROUP}/{KUBERNETES_RBAC_VERSION}",
        "kind": ROLE_BINDING_KIND,
        "metadata": {
            "name": project_admin_role_binding_name(application_name),
            "namespace": project_name,
            "labels": {APPLICATION_LABEL: application_name},
        },
        "roleRef": {
            "apiGroup": KUBERNETES_RBAC_GROUP,
            "kind": "ClusterRole",
            "name": application_admin_cluster_role_name(application_name),
        },
        "subjects": [
            {
                "apiGroup": KUBERNETES_RBAC_GROUP,
                "kind": "Group",
                "name": application_admin_group_name(application_name),
            },
        ],
    }


def project_admin_cluster_role_body(application_name: str) -> dict[str, Any]:
    """Build an application-scoped ClusterRole for namespace administrators."""

    return {
        "apiVersion": f"{KUBERNETES_RBAC_GROUP}/{KUBERNETES_RBAC_VERSION}",
        "kind": CLUSTER_ROLE_KIND,
        "metadata": {
            "name": application_admin_cluster_role_name(application_name),
            "labels": {APPLICATION_LABEL: application_name},
        },
        "rules": [
            {
                "apiGroups": [""],
                "resources": ["pods"],
                "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"],
            },
            {
                "apiGroups": [""],
                "resources": ["pods/log"],
                "verbs": ["get", "list"],
            },
            {
                "apiGroups": [""],
                "resources": [
                    "configmaps",
                    "secrets",
                    "services",
                    "endpoints",
                    "persistentvolumeclaims",
                ],
                "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"],
            },
            {
                "apiGroups": [""],
                "resources": ["serviceaccounts"],
                "verbs": ["get", "list", "watch"],
            },
            {
                "apiGroups": ["apps"],
                "resources": ["deployments", "replicasets", "statefulsets", "daemonsets"],
                "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"],
            },
            {
                "apiGroups": ["apps"],
                "resources": ["deployments/scale", "replicasets/scale", "statefulsets/scale"],
                "verbs": ["get", "update", "patch"],
            },
            {
                "apiGroups": ["batch"],
                "resources": ["jobs", "cronjobs"],
                "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"],
            },
            {
                "apiGroups": ["networking.k8s.io"],
                "resources": ["ingresses"],
                "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"],
            },
            {
                "apiGroups": ["route.openshift.io"],
                "resources": ["routes"],
                "verbs": ["get", "list", "watch", "create", "update", "patch", "delete"],
            },
            {
                "apiGroups": ["", "events.k8s.io"],
                "resources": ["events"],
                "verbs": ["get", "list", "watch"],
            },
        ],
    }
