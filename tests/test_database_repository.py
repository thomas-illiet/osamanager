from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from osamanager.domain.errors import ConflictError
from osamanager.infrastructure.database.models import Base
from osamanager.infrastructure.database.repository import SqlAlchemyApplicationRepository


def test_concurrent_allocations_do_not_reuse_project_numbers(tmp_path: Path) -> None:
    """Verify concurrent project allocations reserve unique sequence numbers."""

    engine = create_engine(
        f"sqlite:///{tmp_path / 'osamanager.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    try:
        repository = SqlAlchemyApplicationRepository(
            sessionmaker(bind=engine, expire_on_commit=False),
        )
        repository.create_application(
            name="billing",
            env="prod",
            display_name=None,
            quota_hard={"pods": "20"},
        )

        def allocate(_: int) -> str:
            """Allocate one generated project name from a worker thread."""

            return repository.allocate_project(
                "billing",
                project_exists=lambda _: False,
            ).name

        with ThreadPoolExecutor(max_workers=8) as executor:
            names = list(executor.map(allocate, range(20)))

        assert len(names) == 20
        assert len(set(names)) == 20
        assert sorted(names)[0] == "ns00000001"
        assert sorted(names)[-1] == "ns00000020"
    finally:
        engine.dispose()


def test_operation_runs_survive_application_deletion(tmp_path: Path) -> None:
    """Verify operation traces are not cascade-deleted with applications."""

    engine = create_engine(f"sqlite:///{tmp_path / 'osamanager.db'}")
    Base.metadata.create_all(engine)
    try:
        repository = SqlAlchemyApplicationRepository(
            sessionmaker(bind=engine, expire_on_commit=False),
        )
        repository.create_application(
            name="billing",
            env="prod",
            display_name=None,
            quota_hard={"pods": "20"},
        )
        run = repository.create_operation_run(
            application_name="billing",
            operation="application.delete",
            payload={},
        )
        repository.start_operation_run(run.id)
        repository.delete_application("billing")
        completed = repository.finish_operation_run(
            run.id,
            status="succeeded",
            message="deleted",
            result={"deleted": True},
        )

        assert completed.application_name == "billing"
        assert completed.status == "succeeded"
        assert completed.result == {"deleted": True}
    finally:
        engine.dispose()


def test_operation_run_status_transitions_are_enforced(
    repository: SqlAlchemyApplicationRepository,
) -> None:
    """Verify operation runs cannot skip or replay status transitions."""

    run = repository.create_operation_run(
        application_name="billing",
        operation="application.reconcile",
        payload={},
    )

    with pytest.raises(ConflictError) as finish_error:
        repository.finish_operation_run(run.id, status="succeeded", message="done")
    assert "cannot transition" in finish_error.value.message

    running = repository.start_operation_run(run.id)
    completed = repository.finish_operation_run(
        run.id,
        status="succeeded",
        message="done",
    )

    assert running.status == "running"
    assert completed.status == "succeeded"
    with pytest.raises(ConflictError) as restart_error:
        repository.start_operation_run(run.id)
    assert "cannot transition" in restart_error.value.message


def test_list_applications_filters_by_status(
    repository: SqlAlchemyApplicationRepository,
) -> None:
    """Verify application listing can be narrowed by reconciliation status."""

    repository.create_application(
        name="billing",
        env="prod",
        display_name=None,
        quota_hard={"pods": "20"},
    )
    repository.create_application(
        name="analytics",
        env="prod",
        display_name=None,
        quota_hard={"pods": "10"},
    )
    repository.create_application(
        name="crm",
        env="prod",
        display_name=None,
        quota_hard={"pods": "5"},
    )
    repository.set_application_status("billing", "Ready")
    repository.set_application_status("analytics", "Ready")
    repository.set_application_status("crm", "Failed")

    ready = repository.list_applications(status="Ready")
    failed = repository.list_applications(status="Failed")
    paged = repository.list_applications(limit=2, skip=1)

    assert [application.name for application in ready] == ["analytics", "billing"]
    assert [application.name for application in failed] == ["crm"]
    assert [application.name for application in paged] == ["billing", "crm"]
    assert repository.list_applications(status="Pending") == []


def test_list_registered_projects_filters_state_and_paginates(
    repository: SqlAlchemyApplicationRepository,
) -> None:
    """Verify global project listing can select active, detached, or all rows."""

    repository.create_application(
        name="billing",
        env="prod",
        display_name=None,
        quota_hard={"pods": "20"},
    )
    repository.create_application(
        name="crm",
        env="prod",
        display_name=None,
        quota_hard={"pods": "10"},
    )
    first = repository.allocate_project("billing", project_exists=lambda _: False)
    second = repository.allocate_project("crm", project_exists=lambda _: False)
    repository.detach_project("billing", first.name)
    third = repository.allocate_project("billing", project_exists=lambda _: False)

    active = repository.list_registered_projects(
        limit=10,
        skip=0,
        state="active",
    )
    deleted = repository.list_registered_projects(
        limit=10,
        skip=0,
        state="deleted",
    )
    all_first_page = repository.list_registered_projects(
        limit=2,
        skip=0,
        state="all",
    )
    all_second_page = repository.list_registered_projects(
        limit=2,
        skip=2,
        state="all",
    )

    assert [(item.project_name, item.application_name, item.state) for item in active] == [
        (second.name, "crm", "active"),
        (third.name, "billing", "active"),
    ]
    assert [(item.project_name, item.application_name, item.state) for item in deleted] == [
        (first.name, "billing", "detached"),
    ]
    assert [(item.project_name, item.state) for item in all_first_page] == [
        (first.name, "detached"),
        (second.name, "active"),
    ]
    assert [(item.project_name, item.state) for item in all_second_page] == [
        (third.name, "active"),
    ]


def test_repository_allows_multiple_queued_runs_for_same_application(tmp_path: Path) -> None:
    """Verify active mutation locking is not enforced by the database repository."""

    engine = create_engine(f"sqlite:///{tmp_path / 'osamanager.db'}")
    Base.metadata.create_all(engine)
    try:
        repository = SqlAlchemyApplicationRepository(
            sessionmaker(bind=engine, expire_on_commit=False),
        )

        first = repository.create_operation_run(
            application_name="billing",
            operation="application.reconcile",
            payload={},
        )
        second = repository.create_operation_run(
            application_name="billing",
            operation="application.update_quota",
            payload={"hard": {"pods": "40"}},
        )

        assert first.status == "queued"
        assert second.status == "queued"
        assert first.application_name == second.application_name
    finally:
        engine.dispose()


def test_concurrent_operation_runs_can_be_persisted_for_same_application(
    tmp_path: Path,
) -> None:
    """Verify same-application operation runs are not serialized by PostgreSQL."""

    engine = create_engine(
        f"sqlite:///{tmp_path / 'osamanager.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    try:
        repository = SqlAlchemyApplicationRepository(
            sessionmaker(bind=engine, expire_on_commit=False),
        )

        def enqueue(index: int) -> str:
            """Persist one queued operation and return its id."""

            return repository.create_operation_run(
                application_name="billing",
                operation="application.reconcile",
                payload={"index": index},
            ).id

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(enqueue, range(2)))

        assert len(results) == 2
        assert len(set(results)) == 2
    finally:
        engine.dispose()
