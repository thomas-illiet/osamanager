from typing import Protocol

from osamanager.application.models import ApplicationCreate, QuotaSpec
from osamanager.application.service import ApplicationService
from osamanager.constants import PROJECT_SEQUENCE_MAX
from osamanager.infrastructure.database.repository import SqlAlchemyApplicationRepository
from osamanager.settings import Settings
from tests.fakes import FakeOpenShiftGateway, FakeTaskDispatcher, LocalOperationTaskRunner


class EnvPatcher(Protocol):
    """Subset of pytest's monkeypatch fixture used by settings tests."""

    def setenv(self, name: str, value: str, prepend: str | None = None) -> None:
        """Set an environment variable for the current test."""

        ...


def _queue_create_application(service: ApplicationService) -> str:
    """Queue a baseline application creation and return its operation id."""

    response = service.create_application(
        ApplicationCreate(name="billing", env="prod", quota=QuotaSpec(hard={"pods": "20"})),
    )
    return response.id


def test_executor_uses_fixed_project_prefix(
    repository: SqlAlchemyApplicationRepository,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify the worker always uses the built-in generated project prefix."""

    service = ApplicationService(repository, FakeTaskDispatcher(), gateway)
    executor = LocalOperationTaskRunner(repository, gateway)

    executor.execute(_queue_create_application(service))
    attach_run = service.attach_project("billing")
    executor.execute(attach_run.id)

    response = service.get_operation(attach_run.id)

    assert response.result is not None
    assert response.result["project"] == {"name": "ns00000001", "managed": True}
    assert response.result["application"]["projectCount"] == 1
    assert "ns00000001" in gateway.projects


def test_project_prefix_setting_is_ignored(
    monkeypatch: EnvPatcher,
) -> None:
    """Verify project prefixes are no longer user-configurable."""

    monkeypatch.setenv("OSAM_DATABASE_URL", "sqlite:///ignored.db")
    monkeypatch.setenv("OSAM_PROJECT_PREFIX", "bad_")

    settings = Settings()

    assert not hasattr(settings, "project_prefix")


def test_sequence_exhaustion_is_reported_on_operation(
    repository: SqlAlchemyApplicationRepository,
    gateway: FakeOpenShiftGateway,
) -> None:
    """Verify sequence exhaustion surfaces through the operation state."""

    service = ApplicationService(repository, FakeTaskDispatcher(), gateway)
    executor = LocalOperationTaskRunner(repository, gateway)
    executor.execute(_queue_create_application(service))
    repository.set_allocation_sequence(PROJECT_SEQUENCE_MAX)

    attach_run = service.attach_project("billing")
    executor.execute(attach_run.id)
    response = service.get_operation(attach_run.id)

    assert response.status == "failed"
    assert response.message is not None
    assert "exhausted" in response.message
