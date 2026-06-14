from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from osamanager.api import openapi_examples as examples
from osamanager.api.dependencies import get_application_service
from osamanager.api.openapi_responses import PROJECT_DISCOVERY_UPSTREAM_ERROR_RESPONSES
from osamanager.application.models import (
    ProblematicProjectsResponse,
    RegisteredProjectPage,
)
from osamanager.application.service import ApplicationService
from osamanager.application.statuses import (
    REGISTERED_PROJECT_STATE_ACTIVE,
    RegisteredProjectStateFilter,
)

router = APIRouter()
ServiceDep = Annotated[ApplicationService, Depends(get_application_service)]
ProjectPageLimit = Annotated[
    int,
    Query(
        description="Maximum number of projects to return.",
        ge=1,
        le=500,
        examples=[100],
    ),
]
ProjectPageSkip = Annotated[
    int,
    Query(
        description="Number of matching projects to skip before returning the page.",
        ge=0,
        examples=[0],
    ),
]
RegisteredProjectStateQuery = Annotated[
    RegisteredProjectStateFilter,
    Query(
        description=(
            "Project registration state to return. Use active for current attachments, "
            "deleted for detached projects, or all for both."
        ),
        examples=["active"],
    ),
]


@router.get(
    "/projects",
    response_model=RegisteredProjectPage,
    tags=["Projects"],
    summary="List registered projects",
    description=(
        "Return projects registered in the OSAManager database using limit/skip pagination. "
        "The state filter defaults to active projects."
    ),
    operation_id="listRegisteredProjects",
    response_description="One page of registered projects.",
    responses={
        status.HTTP_200_OK: {
            "description": "One page of registered projects.",
            "content": {
                "application/json": {
                    "examples": {
                        "active": {
                            "summary": "Active projects",
                            "value": examples.REGISTERED_PROJECT_PAGE_ACTIVE_RESPONSE_EXAMPLE,
                        },
                        "deleted": {
                            "summary": "Deleted projects",
                            "value": examples.REGISTERED_PROJECT_PAGE_DELETED_RESPONSE_EXAMPLE,
                        },
                    },
                },
            },
        },
    },
)
def list_registered_projects(
    service: ServiceDep,
    state: RegisteredProjectStateQuery = REGISTERED_PROJECT_STATE_ACTIVE,
    limit: ProjectPageLimit = 100,
    skip: ProjectPageSkip = 0,
) -> RegisteredProjectPage:
    """List database-registered projects across all applications."""

    return service.list_registered_projects(state=state, limit=limit, skip=skip)


@router.get(
    "/projects/unmanaged",
    response_model=ProblematicProjectsResponse,
    tags=["Projects"],
    summary="List problematic namespaces",
    description=(
        "Return only generated OpenShift Projects matching the ns######## convention "
        "that have at least one OSAManager management problem."
    ),
    operation_id="listUnmanagedProjects",
    response_description="Generated namespaces with detected management problems.",
    responses={
        status.HTTP_200_OK: examples.response_with_example(
            "Generated namespaces with detected management problems.",
            examples.PROBLEMATIC_PROJECTS_RESPONSE_EXAMPLE,
        ),
        **PROJECT_DISCOVERY_UPSTREAM_ERROR_RESPONSES,
    },
)
def list_unmanaged_projects(service: ServiceDep) -> ProblematicProjectsResponse:
    """Return generated namespaces that are not cleanly managed by OSAManager."""

    return service.list_unmanaged_projects()
