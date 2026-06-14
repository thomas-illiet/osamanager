from collections.abc import Sequence

from osamanager.application.models import ApplicationProject
from osamanager.application.ports import ApplicationRecord, OpenShiftGateway
from osamanager.constants import (
    APPLICATION_LABEL,
    ENVIRONMENT_LABEL,
    MANAGED_ANNOTATION,
    OPENSHIFT_DESCRIPTION_ANNOTATION,
    OPENSHIFT_DISPLAY_NAME_ANNOTATION,
    PROJECT_APPLICATION_LABEL,
)
from osamanager.domain.naming import cluster_resource_quota_name
from osamanager.domain.projects import ensure_project_available
from osamanager.domain.scope import ensure_managed_project_in_scope
from osamanager.infrastructure.kubernetes.errors import KubernetesApiError


class ApplicationReconciler:
    """Apply OpenShift resources derived from persisted application state."""

    def __init__(self, gateway: OpenShiftGateway) -> None:
        """Create a reconciler around the cluster gateway port."""

        self._gateway = gateway

    def reconcile(
        self,
        application: ApplicationRecord,
        projects: Sequence[ApplicationProject],
    ) -> None:
        """Apply projects and the ClusterResourceQuota declared by an application."""

        for project in projects:
            ensure_managed_project_in_scope(project)

        display_name = application.display_name or application.name
        for project in projects:
            labels = {
                APPLICATION_LABEL: application.name,
                ENVIRONMENT_LABEL: application.env,
                PROJECT_APPLICATION_LABEL: application.name,
            }
            annotations = {MANAGED_ANNOTATION: str(project.managed).lower()}

            annotations.update(
                {
                    OPENSHIFT_DISPLAY_NAME_ANNOTATION: display_name,
                    OPENSHIFT_DESCRIPTION_ANNOTATION: (
                        f"Managed by OSAManager for application {application.name}."
                    ),
                },
            )
            self._apply_managed_project(project.name, application.name, labels, annotations)

        self._gateway.ensure_cluster_resource_quota(application.name, application.quota_hard)
        self._gateway.ensure_project_admin_cluster_role(application.name)
        for project in projects:
            self._gateway.ensure_project_admin_role_binding(project.name, application.name)

    def delete_external_resources(
        self,
        application: ApplicationRecord,
        projects: Sequence[ApplicationProject],
    ) -> None:
        """Remove OSAManager-owned resources for an application."""

        for project in projects:
            ensure_managed_project_in_scope(project)

        for project in projects:
            self.delete_project_if_present(project.name)

        self.delete_cluster_resource_quota_if_present(cluster_resource_quota_name(application.name))
        self.delete_project_admin_cluster_role_if_present(application.name)

    def delete_project_if_present(self, name: str) -> None:
        """Delete a project and ignore Kubernetes not-found responses."""

        try:
            self._gateway.delete_project(name)
        except KubernetesApiError as error:
            if not error.is_not_found:
                raise

    def delete_cluster_resource_quota_if_present(self, name: str) -> None:
        """Delete a ClusterResourceQuota and ignore Kubernetes not-found responses."""

        try:
            self._gateway.delete_cluster_resource_quota(name)
        except KubernetesApiError as error:
            if not error.is_not_found:
                raise

    def delete_project_admin_cluster_role_if_present(self, application_name: str) -> None:
        """Delete an application admin ClusterRole and ignore Kubernetes not-found responses."""

        try:
            self._gateway.delete_project_admin_cluster_role(application_name)
        except KubernetesApiError as error:
            if not error.is_not_found:
                raise

    def _apply_managed_project(
        self,
        project_name: str,
        application_name: str,
        labels: dict[str, str],
        annotations: dict[str, str],
    ) -> None:
        """Create or patch one managed project for an application."""

        try:
            project = self._gateway.read_project_info(project_name)
        except KubernetesApiError as error:
            if not error.is_not_found:
                raise
            self._gateway.create_project(
                project_name,
                labels=labels,
                annotations=annotations,
            )
            return

        ensure_project_available(project, application_name)
        self._gateway.patch_project_metadata(
            project_name,
            labels=labels,
            annotations=annotations,
        )
