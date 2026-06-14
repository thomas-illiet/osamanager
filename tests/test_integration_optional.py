import os

import pytest
from fastapi.testclient import TestClient

from osamanager.main import create_app

pytestmark = pytest.mark.skipif(
    os.environ.get("OSAM_INTEGRATION") != "1" or not os.environ.get("OSAM_DATABASE_URL"),
    reason=(
        "set OSAM_INTEGRATION=1, OSAM_DATABASE_URL, and a real kubeconfig to run integration tests"
    ),
)


def test_list_applications_against_configured_cluster() -> None:
    """Verify the configured cluster can serve the applications endpoint."""

    with TestClient(create_app()) as client:
        response = client.get("/applications")

    assert response.status_code == 200
    assert isinstance(response.json(), list)
