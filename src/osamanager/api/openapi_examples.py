from typing import Any

from fastapi.openapi.models import Example

OpenApiResponse = dict[str, Any]

RUN_ID_EXAMPLE = "00000000-0000-0000-0000-000000000000"
QUEUED_AT_EXAMPLE = "2026-06-12T10:15:30Z"
STARTED_AT_EXAMPLE = "2026-06-12T10:15:31Z"
FINISHED_AT_EXAMPLE = "2026-06-12T10:15:32Z"

APPLICATION_CREATE_REQUEST_EXAMPLES: dict[str, Example] = {
    "minimal": {
        "summary": "Application with one quota",
        "value": {
            "name": "billing",
            "env": "prod",
            "quota": {"hard": {"pods": "20"}},
        },
    },
    "withDisplayName": {
        "summary": "Application with display name",
        "value": {
            "name": "billing",
            "env": "prod",
            "displayName": "Billing Platform",
            "quota": {
                "hard": {
                    "requests.cpu": "4",
                    "requests.memory": "8Gi",
                    "pods": "20",
                },
            },
        },
    },
}

QUOTA_UPDATE_REQUEST_EXAMPLES: dict[str, Example] = {
    "scaleUp": {
        "summary": "Increase CPU, memory, and pod limits",
        "value": {
            "hard": {
                "requests.cpu": "8",
                "requests.memory": "16Gi",
                "pods": "40",
            },
        },
    },
}

PROJECT_ATTACH_REQUEST_EXAMPLES: dict[str, Example] = {
    "allocateManagedProject": {
        "summary": "Allocate a generated project owned by OSAManager",
        "value": {},
    },
}

HEALTH_RESPONSE_EXAMPLE = {"status": "ok"}

DEEP_HEALTH_RESPONSE_EXAMPLE = {
    "status": "ok",
    "checks": {
        "database": {"status": "ok"},
        "databaseSchema": {
            "status": "ok",
            "details": {
                "current": "0004_active_operation_lock",
                "head": "0004_active_operation_lock",
            },
        },
        "redisBroker": {"status": "ok"},
        "redisResultBackend": {"status": "ok"},
        "openshiftProjects": {"status": "ok"},
        "openshiftQuotas": {"status": "ok"},
        "openshiftRbac": {"status": "ok"},
    },
}

DEEP_HEALTH_ERROR_RESPONSE_EXAMPLE = {
    "status": "error",
    "checks": {
        "database": {"status": "ok"},
        "databaseSchema": {
            "status": "ok",
            "details": {
                "current": "0004_active_operation_lock",
                "head": "0004_active_operation_lock",
            },
        },
        "redisBroker": {"status": "error", "message": "connection refused"},
        "redisResultBackend": {"status": "ok"},
        "openshiftProjects": {"status": "ok"},
        "openshiftQuotas": {"status": "ok"},
        "openshiftRbac": {"status": "ok"},
    },
}

APPLICATION_RESPONSE_EXAMPLE = {
    "name": "billing",
    "env": "prod",
    "displayName": "Billing Platform",
    "quota": {
        "hard": {
            "requests.cpu": "4",
            "requests.memory": "8Gi",
            "pods": "20",
        },
    },
    "clusterResourceQuotaName": "app-billing",
    "projectCount": 1,
    "status": "Ready",
}

APPLICATION_LIST_RESPONSE_EXAMPLE = [APPLICATION_RESPONSE_EXAMPLE]

QUOTA_STATUS_RESPONSE_EXAMPLE = {
    "applicationName": "billing",
    "clusterResourceQuotaName": "app-billing",
    "total": {
        "hard": {
            "requests.cpu": "4",
            "requests.memory": "8Gi",
            "pods": "20",
        },
        "used": {
            "requests.cpu": "1500m",
            "requests.memory": "3Gi",
            "pods": "7",
        },
    },
}

PROJECT_PAGE_RESPONSE_EXAMPLE = {
    "items": [
        {"name": "ns00000001", "managed": True},
        {"name": "ns00000002", "managed": True},
    ],
    "nextCursor": "ns00000002",
}

REGISTERED_PROJECT_PAGE_ACTIVE_RESPONSE_EXAMPLE = {
    "items": [
        {
            "name": "ns00000001",
            "managed": True,
            "applicationName": "billing",
            "state": "active",
        },
        {
            "name": "ns00000002",
            "managed": True,
            "applicationName": "crm",
            "state": "active",
        },
    ],
    "limit": 100,
    "skip": 0,
}

REGISTERED_PROJECT_PAGE_DELETED_RESPONSE_EXAMPLE = {
    "items": [
        {
            "name": "ns00000003",
            "managed": True,
            "applicationName": "billing",
            "state": "deleted",
        },
    ],
    "limit": 100,
    "skip": 0,
}

PROBLEMATIC_PROJECTS_RESPONSE_EXAMPLE = {
    "count": 2,
    "items": [
        {
            "name": "ns00000002",
            "clusterApplicationName": "billing",
            "databaseApplicationName": None,
            "databaseManaged": None,
            "managedAnnotation": "true",
            "issues": ["missingDatabaseAttachment"],
        },
        {
            "name": "ns00000005",
            "clusterApplicationName": "crm",
            "databaseApplicationName": "billing",
            "databaseManaged": True,
            "managedAnnotation": "true",
            "issues": ["conflictingApplicationLabel"],
        },
    ],
}

OPERATION_RESPONSE_EXAMPLE = {
    "id": RUN_ID_EXAMPLE,
    "operation": "application.attach_project",
    "applicationName": "billing",
    "status": "succeeded",
    "message": "Project is allocated and application resources are synchronized.",
    "result": {
        "project": {"name": "ns00000001", "managed": True},
        "application": APPLICATION_RESPONSE_EXAMPLE,
    },
    "queuedAt": QUEUED_AT_EXAMPLE,
    "startedAt": STARTED_AT_EXAMPLE,
    "finishedAt": FINISHED_AT_EXAMPLE,
}

APPLICATION_NOT_FOUND_EXAMPLE = {
    "detail": {"message": "application 'billing' was not found"},
}

OPERATION_NOT_FOUND_EXAMPLE = {
    "detail": {"message": f"operation run '{RUN_ID_EXAMPLE}' was not found"},
}

ACTIVE_OPERATION_CONFLICT_EXAMPLE = {
    "detail": {
        "message": (
            "application 'billing' already has active operation run "
            f"'{RUN_ID_EXAMPLE}' (application.reconcile) with status 'queued'"
        ),
    },
}

KUBERNETES_FORBIDDEN_EXAMPLE = {
    "detail": {
        "message": "Forbidden",
        "reason": "Forbidden",
        "upstreamStatus": 403,
    },
}

PROJECT_DISCOVERY_FORBIDDEN_EXAMPLE = {
    "detail": {
        "message": "Forbidden",
        "reason": "Forbidden",
        "upstreamStatus": 403,
    },
}

KUBERNETES_BAD_GATEWAY_EXAMPLE = {
    "detail": {
        "message": "Unexpected Kubernetes status",
        "reason": "Unexpected Kubernetes status",
        "upstreamStatus": 302,
    },
}


def queued_operation(operation: str) -> dict[str, Any]:
    """Return a queued asynchronous operation example for one mutation."""

    return {
        "id": RUN_ID_EXAMPLE,
        "operation": operation,
        "applicationName": "billing",
        "status": "queued",
        "message": None,
        "result": None,
        "queuedAt": QUEUED_AT_EXAMPLE,
        "startedAt": None,
        "finishedAt": None,
    }


def response_with_example(description: str, value: object) -> OpenApiResponse:
    """Return a FastAPI response metadata entry with one JSON example."""

    return {
        "description": description,
        "content": {"application/json": {"example": value}},
    }


def model_response_with_example(
    model: type[object],
    description: str,
    value: object,
) -> OpenApiResponse:
    """Return a FastAPI response metadata entry with a model and JSON example."""

    response = response_with_example(description, value)
    response["model"] = model
    return response
