from fastapi.testclient import TestClient

from tests.api_helpers import assert_accepted, create_application, execute_operation
from tests.fakes import FakeOpenShiftGateway, LocalOperationTaskRunner


def test_update_quota(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify quota updates are queued and applied by the worker."""

    create_application(client, executor)

    response = client.patch(
        "/applications/billing/quota",
        json={"hard": {"requests.cpu": "8", "requests.memory": "16Gi", "pods": "40"}},
    )
    completed = execute_operation(client, executor, assert_accepted(response))

    assert completed["status"] == "succeeded"
    assert completed["result"]["application"]["quota"]["hard"]["pods"] == "40"
    assert gateway.cluster_resource_quotas["app-billing"]["spec"]["quota"]["hard"]["pods"] == "40"


def test_get_quota_status_reads_live_cluster_resource_quota_total(
    client: TestClient,
    executor: LocalOperationTaskRunner,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify live quota status returns aggregate hard limits and usage."""

    create_application(client, executor)
    gateway.cluster_resource_quotas["app-billing"]["status"] = {
        "total": {
            "used": {
                "requests.cpu": "1500m",
                "pods": "7",
            },
        },
    }

    response = client.get("/applications/billing/quota/status")

    assert response.status_code == 200
    assert response.json() == {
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
                "pods": "7",
            },
        },
    }


def test_get_quota_status_unknown_application_returns_not_found(client: TestClient) -> None:
    """Verify quota status reads keep the application existence contract."""

    response = client.get("/applications/missing/quota/status")

    assert response.status_code == 404
    assert response.json()["detail"]["message"] == "application 'missing' was not found"
