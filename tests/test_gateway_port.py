from osamanager.application.ports import OpenShiftGateway
from tests.fakes import FakeOpenShiftGateway


def test_fake_gateway_implements_openshift_gateway_port() -> None:
    """Verify the fake gateway satisfies the OpenShift gateway protocol."""

    assert isinstance(FakeOpenShiftGateway(), OpenShiftGateway)
