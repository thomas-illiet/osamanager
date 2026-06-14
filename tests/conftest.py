from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from osamanager.application.service import ApplicationService
from osamanager.infrastructure.database.models import Base
from osamanager.infrastructure.database.repository import SqlAlchemyApplicationRepository
from osamanager.main import create_app
from tests.fakes import (
    FakeApplicationMutationGuard,
    FakeOpenShiftGateway,
    FakeTaskDispatcher,
    LocalOperationTaskRunner,
)


@pytest.fixture
def session_factory() -> Iterator[Callable[[], Session]]:
    """Return an isolated SQLite session factory for each test."""

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def repository(
    session_factory: Callable[[], Session],
) -> SqlAlchemyApplicationRepository:
    """Return a repository bound to the isolated test database."""

    return SqlAlchemyApplicationRepository(session_factory)


@pytest.fixture
def gateway() -> FakeOpenShiftGateway:
    """Return an in-memory OpenShift gateway for tests."""

    return FakeOpenShiftGateway()


@pytest.fixture
def dispatcher() -> FakeTaskDispatcher:
    """Return an in-memory task dispatcher for tests."""

    return FakeTaskDispatcher()


@pytest.fixture
def mutation_guard() -> FakeApplicationMutationGuard:
    """Return an in-memory application mutation guard for tests."""

    return FakeApplicationMutationGuard()


@pytest.fixture
def executor(
    repository: SqlAlchemyApplicationRepository,
    gateway: FakeOpenShiftGateway,
    mutation_guard: FakeApplicationMutationGuard,
) -> LocalOperationTaskRunner:
    """Return a local dedicated-task runner bound to isolated test dependencies."""

    return LocalOperationTaskRunner(repository, gateway, mutation_guard)


@pytest.fixture
def client(
    repository: SqlAlchemyApplicationRepository,
    dispatcher: FakeTaskDispatcher,
    gateway: FakeOpenShiftGateway,
    mutation_guard: FakeApplicationMutationGuard,
) -> Iterator[TestClient]:
    """Return a FastAPI test client with injected fakes."""

    app = create_app(ApplicationService(repository, dispatcher, gateway, mutation_guard))
    with TestClient(app) as test_client:
        yield test_client
