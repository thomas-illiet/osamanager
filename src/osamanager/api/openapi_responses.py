from typing import Any

from fastapi import status

from osamanager.api import openapi_examples as examples
from osamanager.application.models import KubernetesErrorResponse, ServiceErrorResponse

OpenApiResponse = dict[str, Any]
OpenApiResponses = dict[int | str, OpenApiResponse]

NOT_FOUND_RESPONSE: OpenApiResponse = examples.model_response_with_example(
    ServiceErrorResponse,
    "The requested application or project attachment does not exist.",
    examples.APPLICATION_NOT_FOUND_EXAMPLE,
)
CONFLICT_RESPONSE: OpenApiResponse = examples.model_response_with_example(
    ServiceErrorResponse,
    "The request violates an application rule, or another operation is already queued "
    "or running for the same application.",
    examples.ACTIVE_OPERATION_CONFLICT_EXAMPLE,
)
KUBERNETES_FORBIDDEN_RESPONSE: OpenApiResponse = examples.model_response_with_example(
    KubernetesErrorResponse,
    "The Kubernetes or OpenShift API rejected the operation.",
    examples.KUBERNETES_FORBIDDEN_EXAMPLE,
)
KUBERNETES_BAD_GATEWAY_RESPONSE: OpenApiResponse = examples.model_response_with_example(
    KubernetesErrorResponse,
    "The Kubernetes client returned an unexpected upstream status.",
    examples.KUBERNETES_BAD_GATEWAY_EXAMPLE,
)
UPSTREAM_ERROR_RESPONSES: OpenApiResponses = {
    status.HTTP_403_FORBIDDEN: KUBERNETES_FORBIDDEN_RESPONSE,
    status.HTTP_502_BAD_GATEWAY: KUBERNETES_BAD_GATEWAY_RESPONSE,
}
READ_ERROR_RESPONSES: OpenApiResponses = {
    status.HTTP_404_NOT_FOUND: NOT_FOUND_RESPONSE,
    **UPSTREAM_ERROR_RESPONSES,
}
WRITE_ERROR_RESPONSES: OpenApiResponses = {
    status.HTTP_404_NOT_FOUND: NOT_FOUND_RESPONSE,
    status.HTTP_409_CONFLICT: CONFLICT_RESPONSE,
    **UPSTREAM_ERROR_RESPONSES,
}
OPERATION_NOT_FOUND_RESPONSE: OpenApiResponse = examples.model_response_with_example(
    ServiceErrorResponse,
    "The requested operation run does not exist.",
    examples.OPERATION_NOT_FOUND_EXAMPLE,
)

PROJECT_DISCOVERY_FORBIDDEN_RESPONSE: OpenApiResponse = examples.model_response_with_example(
    KubernetesErrorResponse,
    "The Kubernetes or OpenShift API rejected the project discovery read.",
    examples.PROJECT_DISCOVERY_FORBIDDEN_EXAMPLE,
)
PROJECT_DISCOVERY_UPSTREAM_ERROR_RESPONSES: OpenApiResponses = {
    status.HTTP_403_FORBIDDEN: PROJECT_DISCOVERY_FORBIDDEN_RESPONSE,
    status.HTTP_502_BAD_GATEWAY: KUBERNETES_BAD_GATEWAY_RESPONSE,
}
