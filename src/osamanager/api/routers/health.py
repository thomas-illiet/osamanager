from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from osamanager.api import openapi_examples as examples
from osamanager.api.dependencies import get_deep_health_checker
from osamanager.application.models import DeepHealthResponse, HealthResponse
from osamanager.infrastructure.health import DeepHealthChecker

router = APIRouter()
DeepHealthCheckerDep = Annotated[DeepHealthChecker, Depends(get_deep_health_checker)]


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    tags=["Health"],
    summary="Check API health",
    description="Return a small response when the API process is alive.",
    operation_id="checkHealth",
    response_description="The API is reachable.",
    responses={
        status.HTTP_200_OK: examples.response_with_example(
            "The API is reachable.",
            examples.HEALTH_RESPONSE_EXAMPLE,
        ),
    },
)
def health() -> HealthResponse:
    """Return a lightweight liveness response for probes and smoke tests."""

    return HealthResponse(status="ok")


@router.get(
    "/health/deep",
    response_model=DeepHealthResponse,
    response_model_exclude_none=True,
    status_code=status.HTTP_200_OK,
    tags=["Health"],
    summary="Check API dependency health",
    description="Return strict readiness diagnostics for every runtime dependency.",
    operation_id="checkDeepHealth",
    response_description="Runtime dependencies are healthy.",
    responses={
        status.HTTP_200_OK: examples.response_with_example(
            "Runtime dependencies are healthy.",
            examples.DEEP_HEALTH_RESPONSE_EXAMPLE,
        ),
        status.HTTP_503_SERVICE_UNAVAILABLE: examples.response_with_example(
            "At least one runtime dependency is unavailable.",
            examples.DEEP_HEALTH_ERROR_RESPONSE_EXAMPLE,
        ),
    },
)
def deep_health(
    checker: DeepHealthCheckerDep,
    response: Response,
) -> DeepHealthResponse:
    """Return strict dependency checks for readiness and diagnostics."""

    result = checker.check()
    if result.status != "ok":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result
