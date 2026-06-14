from typing import Any

from fastapi.testclient import TestClient
from httpx import Response as HttpResponse

from tests.fakes import LocalOperationTaskRunner


def assert_accepted(response: HttpResponse) -> str:
    """Return the operation id from an accepted API response."""

    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "queued"
    assert response.headers["location"] == f"/operations/{body['id']}"
    return str(body["id"])


def execute_operation(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    run_id: str,
) -> dict[str, Any]:
    """Execute a queued operation and return its polled API representation."""

    executor.execute(run_id)
    response = client.get(f"/operations/{run_id}")
    assert response.status_code == 200
    return response.json()


def create_application(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    name: str = "billing",
    env: str = "prod",
) -> dict[str, Any]:
    """Create a baseline application through the asynchronous HTTP API."""

    response = client.post(
        "/applications",
        json={
            "name": name,
            "env": env,
            "displayName": "Billing",
            "quota": {
                "hard": {
                    "requests.cpu": "4",
                    "requests.memory": "8Gi",
                    "pods": "20",
                },
            },
        },
    )
    return execute_operation(client, executor, assert_accepted(response))


def attach_project(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    name: str = "billing",
) -> dict[str, Any]:
    """Attach a generated project and return the completed operation."""

    response = client.post(f"/applications/{name}/projects")
    return execute_operation(client, executor, assert_accepted(response))
