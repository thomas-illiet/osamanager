from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from osamanager.application.statuses import OperationStatus, RegisteredProjectState
from osamanager.constants import DNS_LABEL_PATTERN

ApplicationName = Annotated[
    str,
    Field(
        description="DNS-compatible application identifier used as the Kubernetes resource name.",
        examples=["billing"],
        max_length=50,
        pattern=DNS_LABEL_PATTERN,
    ),
]
EnvironmentName = Annotated[
    str,
    Field(
        description="DNS-compatible environment label applied to application projects.",
        examples=["prod"],
        max_length=63,
        pattern=DNS_LABEL_PATTERN,
    ),
]
ProjectName = Annotated[
    str,
    Field(
        description="DNS-compatible OpenShift project name.",
        examples=["ns00000001"],
        max_length=63,
        pattern=DNS_LABEL_PATTERN,
    ),
]
ProblematicProjectIssue = Literal[
    "missingDatabaseAttachment",
    "legacyDatabaseAttachment",
    "managedAnnotationNotTrue",
    "missingApplicationLabel",
    "conflictingApplicationLabel",
]


class StrictModel(BaseModel):
    """Base model that rejects unknown API fields and supports alias input."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class QuotaSpec(StrictModel):
    """Hard quota limits applied through an OpenShift ClusterResourceQuota."""

    hard: dict[str, str] = Field(
        description="Kubernetes resource names mapped to quota quantities.",
        examples=[{"requests.cpu": "4", "requests.memory": "8Gi", "pods": "20"}],
        min_length=1,
    )

    @field_validator("hard")
    @classmethod
    def validate_hard(cls, value: dict[str, str]) -> dict[str, str]:
        """Reject empty quota keys or quantities before touching Kubernetes."""

        for resource_name, resource_value in value.items():
            if not resource_name.strip():
                message = "quota resource names must not be empty"
                raise ValueError(message)
            if not resource_value.strip():
                message = "quota resource values must not be empty"
                raise ValueError(message)
        return value


class ApplicationProject(StrictModel):
    """Project membership declared by an application spec."""

    name: ProjectName
    managed: bool = Field(
        description=(
            "True for projects created and deleted by OSAManager. False is a legacy "
            "database state that is rejected during reconciliation."
        ),
        examples=[True],
    )


class ApplicationCreate(StrictModel):
    """Request body used to queue application creation and reconciliation."""

    name: ApplicationName
    env: EnvironmentName
    display_name: str | None = Field(
        default=None,
        description="Human-readable application label for dashboards or inventory views.",
        examples=["Billing Platform"],
        max_length=120,
        alias="displayName",
    )
    quota: QuotaSpec


class QuotaUpdate(StrictModel):
    """Request body used to replace an application's hard quota limits."""

    hard: dict[str, str] = Field(
        description="Replacement quota values for the managed ClusterResourceQuota.",
        examples=[{"requests.cpu": "8", "requests.memory": "16Gi", "pods": "40"}],
        min_length=1,
    )

    @field_validator("hard")
    @classmethod
    def validate_hard(cls, value: dict[str, str]) -> dict[str, str]:
        """Reuse quota validation for patch payloads."""

        return QuotaSpec(hard=value).hard


class QuotaUsageTotal(StrictModel):
    """Total quota limits and consumption reported by OpenShift."""

    hard: dict[str, str] = Field(
        description="Effective hard quota limits reported for the ClusterResourceQuota.",
        examples=[{"requests.cpu": "4", "requests.memory": "8Gi", "pods": "20"}],
    )
    used: dict[str, str] = Field(
        description="Current aggregate quota consumption reported by OpenShift.",
        examples=[{"requests.cpu": "1500m", "requests.memory": "3Gi", "pods": "7"}],
    )


class ApplicationQuotaStatusResponse(StrictModel):
    """Live aggregate quota consumption for one application."""

    application_name: str = Field(
        alias="applicationName",
        description="Application targeted by the quota status read.",
        examples=["billing"],
    )
    cluster_resource_quota_name: str = Field(
        alias="clusterResourceQuotaName",
        description="Name of the OpenShift ClusterResourceQuota read for this application.",
        examples=["app-billing"],
    )
    total: QuotaUsageTotal = Field(
        description="Aggregate hard limits and current consumption for the application.",
    )


class ProjectAttachRequest(StrictModel):
    """Optional empty body used to request one generated managed project."""


class ApplicationResponse(StrictModel):
    """Public representation of an application without embedding large project lists."""

    name: str = Field(description="Application name.", examples=["billing"])
    env: EnvironmentName
    display_name: str | None = Field(
        default=None,
        description="Human-readable application label.",
        examples=["Billing Platform"],
        alias="displayName",
    )
    quota: QuotaSpec
    cluster_resource_quota_name: str | None = Field(
        default=None,
        description="Name of the OpenShift ClusterResourceQuota managed for this application.",
        examples=["app-billing"],
        alias="clusterResourceQuotaName",
    )
    project_count: int = Field(
        description="Number of projects attached to the application.",
        examples=[1],
        alias="projectCount",
    )
    status: str = Field(
        description="Current application reconciliation status.",
        examples=["Ready"],
    )


class ApplicationProjectPage(StrictModel):
    """Cursor-paginated list of projects attached to an application."""

    items: list[ApplicationProject] = Field(
        description="Current page of active projects.",
        examples=[[{"name": "ns00000001", "managed": True}]],
    )
    next_cursor: str | None = Field(
        default=None,
        alias="nextCursor",
        description="Cursor to pass to the next request, or null when the page is complete.",
        examples=["ns00000100"],
    )


class RegisteredProject(StrictModel):
    """Project attachment registered in the OSAManager database."""

    name: ProjectName
    managed: bool = Field(
        description="Whether OSAManager owns the project lifecycle.",
        examples=[True],
    )
    application_name: ApplicationName = Field(
        alias="applicationName",
        description="Application that owns the project attachment.",
        examples=["billing"],
    )
    state: RegisteredProjectState = Field(
        description="Current public project state.",
        examples=["active"],
    )


class RegisteredProjectPage(StrictModel):
    """Offset-paginated list of projects registered in the database."""

    items: list[RegisteredProject] = Field(
        description="Current page of registered projects.",
        examples=[
            [
                {
                    "name": "ns00000001",
                    "managed": True,
                    "applicationName": "billing",
                    "state": "active",
                },
            ]
        ],
    )
    limit: int = Field(
        description="Maximum number of projects requested.",
        examples=[100],
        ge=1,
    )
    skip: int = Field(
        description="Number of matching projects skipped before this page.",
        examples=[0],
        ge=0,
    )


class ProblematicProject(StrictModel):
    """Generated OpenShift project that is not cleanly managed by OSAManager."""

    name: ProjectName
    cluster_application_name: str | None = Field(
        default=None,
        alias="clusterApplicationName",
        description="Application owner label currently present on the OpenShift Project.",
        examples=["billing"],
    )
    database_application_name: str | None = Field(
        default=None,
        alias="databaseApplicationName",
        description="Active OSAManager application attachment found in the database.",
        examples=["billing"],
    )
    database_managed: bool | None = Field(
        default=None,
        alias="databaseManaged",
        description="Managed flag stored on the active database attachment, if any.",
        examples=[True],
    )
    managed_annotation: str | None = Field(
        default=None,
        alias="managedAnnotation",
        description="Raw osamanager.io/managed annotation value on the OpenShift Project.",
        examples=["true"],
    )
    issues: list[ProblematicProjectIssue] = Field(
        description="Detected management problems for this generated namespace.",
        examples=[["missingDatabaseAttachment"]],
        min_length=1,
    )


class ProblematicProjectsResponse(StrictModel):
    """Response containing only generated namespaces with detected management problems."""

    count: int = Field(
        description="Number of problematic generated namespaces returned.",
        examples=[1],
        ge=0,
    )
    items: list[ProblematicProject] = Field(
        description="Generated namespaces with at least one detected issue.",
        examples=[
            [
                {
                    "name": "ns00000001",
                    "clusterApplicationName": None,
                    "databaseApplicationName": None,
                    "databaseManaged": None,
                    "managedAnnotation": None,
                    "issues": ["missingDatabaseAttachment"],
                },
            ],
        ],
    )


class OperationRunResponse(StrictModel):
    """Traceable asynchronous operation result."""

    id: str = Field(description="Stable operation run identifier.")
    operation: str = Field(
        description="Operation executed by the worker.",
        examples=["application.create"],
    )
    application_name: str = Field(
        alias="applicationName",
        description="Application targeted by the operation.",
        examples=["billing"],
    )
    status: OperationStatus = Field(
        description="Current operation status.",
        examples=["queued"],
    )
    message: str | None = Field(
        default=None,
        description="Human-readable operation result or failure detail.",
        examples=["Application resources are synchronized."],
    )
    result: dict[str, Any] | None = Field(
        default=None,
        description="Operation-specific result payload once the worker finishes.",
        examples=[{"project": {"name": "ns00000001", "managed": True}}],
    )
    queued_at: str = Field(
        alias="queuedAt",
        description="UTC timestamp at which the operation was accepted.",
        examples=["2026-06-12T10:15:30Z"],
    )
    started_at: str | None = Field(
        default=None,
        alias="startedAt",
        description="UTC timestamp at which a worker started the operation.",
        examples=["2026-06-12T10:15:30Z"],
    )
    finished_at: str | None = Field(
        default=None,
        alias="finishedAt",
        description="UTC timestamp at which the operation finished, if available.",
        examples=["2026-06-12T10:15:31Z"],
    )


class HealthResponse(StrictModel):
    """Response returned by the health endpoint."""

    status: Literal["ok"] = Field(description="API liveness status.", examples=["ok"])


class DependencyHealthCheck(StrictModel):
    """Status returned for one deep health dependency check."""

    status: Literal["ok", "error", "skipped"] = Field(
        description="Dependency check status.",
        examples=["ok"],
    )
    message: str | None = Field(
        default=None,
        description="Short diagnostic message when the check is not healthy.",
        examples=["connection refused"],
    )
    details: dict[str, Any] | None = Field(
        default=None,
        description="Optional structured details for diagnostics.",
        examples=[{"current": "0004_active_operation_lock", "head": "0004_active_operation_lock"}],
    )


class DeepHealthResponse(StrictModel):
    """Response returned by the deep health endpoint."""

    status: Literal["ok", "error"] = Field(
        description="Overall dependency health status.",
        examples=["ok"],
    )
    checks: dict[str, DependencyHealthCheck] = Field(
        description="Per-dependency health checks keyed by stable dependency name.",
        examples=[
            {
                "database": {"status": "ok"},
                "databaseSchema": {
                    "status": "ok",
                    "details": {
                        "current": "0004_active_operation_lock",
                        "head": "0004_active_operation_lock",
                    },
                },
            }
        ],
    )


class ServiceErrorDetail(StrictModel):
    """HTTP error detail produced by business rule failures."""

    message: str = Field(
        description="Human-readable explanation of the failure.",
        examples=["application 'billing' was not found"],
    )


class ServiceErrorResponse(StrictModel):
    """Envelope used for domain-level HTTP errors."""

    detail: ServiceErrorDetail


class KubernetesErrorDetail(ServiceErrorDetail):
    """HTTP error detail produced from an upstream Kubernetes API failure."""

    reason: str = Field(
        description="Reason reported by the Kubernetes API.",
        examples=["Forbidden"],
    )
    upstream_status: int = Field(
        description="Original status code reported by the Kubernetes API.",
        examples=[403],
        alias="upstreamStatus",
    )


class KubernetesErrorResponse(StrictModel):
    """Envelope used for upstream Kubernetes API errors."""

    detail: KubernetesErrorDetail
