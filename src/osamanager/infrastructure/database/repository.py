from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from osamanager.application.models import ApplicationProject
from osamanager.application.ports import (
    ActiveProjectAttachment,
    ApplicationRecord,
    OperationRun,
    ProjectPage,
    RegisteredProjectRecord,
)
from osamanager.application.statuses import (
    APPLICATION_STATUS_PENDING,
    OPERATION_STATUS_FAILED,
    OPERATION_STATUS_QUEUED,
    OPERATION_STATUS_RUNNING,
    OPERATION_STATUS_SUCCEEDED,
    PROJECT_STATE_ACTIVE,
    PROJECT_STATE_DETACHED,
    REGISTERED_PROJECT_STATE_ACTIVE,
    REGISTERED_PROJECT_STATE_DELETED,
    RegisteredProjectStateFilter,
    operation_transition_allowed,
)
from osamanager.constants import PROJECT_SEQUENCE_MAX
from osamanager.domain.errors import ConflictError, NotFoundError
from osamanager.domain.naming import generated_project_name
from osamanager.infrastructure.database.models import (
    ApplicationProjectRow,
    ApplicationRow,
    AuditEventRow,
    OperationRunRow,
    ProjectAllocationSequenceRow,
    utc_now,
)

SEQUENCE_SINGLETON_ID = 1
MAX_ALLOCATION_ATTEMPTS = PROJECT_SEQUENCE_MAX


@dataclass(slots=True)
class AuditEvent:
    """Audit event payload to append within an existing transaction."""

    application_name: str | None
    action: str
    payload: dict[str, Any]
    result: str
    error: str | None = None
    actor: str | None = None


class SqlAlchemyApplicationRepository:
    """PostgreSQL-backed application repository."""

    def __init__(self, session_factory: Callable[[], Session]) -> None:
        """Create a repository from a SQLAlchemy session factory."""

        self._session_factory = session_factory

    def create_application(
        self,
        *,
        name: str,
        env: str,
        display_name: str | None,
        quota_hard: Mapping[str, str],
        actor: str | None = None,
    ) -> ApplicationRecord:
        """Persist a new application and record its creation audit event."""

        with self._session_factory() as session, session.begin():
            row = ApplicationRow(
                name=name,
                env=env,
                display_name=display_name,
                quota_hard=dict(quota_hard),
                status=APPLICATION_STATUS_PENDING,
            )
            session.add(row)
            self._record_audit_in_session(
                session,
                AuditEvent(
                    application_name=name,
                    action="application.created",
                    payload={
                        "env": env,
                        "displayName": display_name,
                        "quota": {"hard": dict(quota_hard)},
                    },
                    result=OPERATION_STATUS_SUCCEEDED,
                    actor=actor,
                ),
            )
            try:
                session.flush()
            except IntegrityError as error:
                message = f"application {name!r} already exists"
                raise ConflictError(message) from error
            return self._application_record(session, row)

    def list_applications(
        self,
        *,
        status: str | None = None,
        limit: int = 100,
        skip: int = 0,
    ) -> list[ApplicationRecord]:
        """Return persisted applications ordered by name, filtered and paginated."""

        with self._session_factory() as session:
            statement = select(ApplicationRow)
            if status is not None:
                statement = statement.where(ApplicationRow.status == status)
            rows = session.scalars(
                statement.order_by(ApplicationRow.name).offset(skip).limit(limit)
            ).all()
            return [self._application_record(session, row) for row in rows]

    def get_application(self, name: str) -> ApplicationRecord:
        """Return one persisted application by name."""

        with self._session_factory() as session:
            row = self._application_row(session, name)
            return self._application_record(session, row)

    def application_exists(self, name: str) -> bool:
        """Return whether one persisted application exists."""

        with self._session_factory() as session:
            return session.get(ApplicationRow, name) is not None

    def update_quota(
        self,
        name: str,
        hard: Mapping[str, str],
        *,
        actor: str | None = None,
    ) -> ApplicationRecord:
        """Replace an application's hard quota and record the audit event."""

        with self._session_factory() as session, session.begin():
            row = self._application_row(session, name)
            row.quota_hard = dict(hard)
            row.status = APPLICATION_STATUS_PENDING
            self._record_audit_in_session(
                session,
                AuditEvent(
                    application_name=name,
                    action="application.quota_updated",
                    payload={"hard": dict(hard)},
                    result=OPERATION_STATUS_SUCCEEDED,
                    actor=actor,
                ),
            )
            session.flush()
            return self._application_record(session, row)

    def set_application_status(self, name: str, status: str) -> ApplicationRecord:
        """Persist the current reconciliation status for an application."""

        with self._session_factory() as session, session.begin():
            row = self._application_row(session, name)
            row.status = status
            session.flush()
            return self._application_record(session, row)

    def delete_application(self, name: str, *, actor: str | None = None) -> None:
        """Delete an application and record the deletion audit event."""

        with self._session_factory() as session, session.begin():
            row = self._application_row(session, name)
            self._record_audit_in_session(
                session,
                AuditEvent(
                    application_name=name,
                    action="application.deleted",
                    payload={"projectCount": self._active_project_count(session, name)},
                    result=OPERATION_STATUS_SUCCEEDED,
                    actor=actor,
                ),
            )
            session.delete(row)

    def list_application_projects(
        self, name: str, *, limit: int, cursor: str | None
    ) -> ProjectPage:
        """Return one cursor page of active projects for an application."""

        with self._session_factory() as session:
            self._application_row(session, name)
            statement = self._active_projects_statement(name)
            if cursor:
                statement = statement.where(ApplicationProjectRow.project_name > cursor)
            rows = session.scalars(statement.limit(limit + 1)).all()
            visible_rows = rows[:limit]
            items = [self._project_from_row(row) for row in visible_rows]
            next_cursor = items[-1].name if len(rows) > limit and items else None
            return ProjectPage(items=items, next_cursor=next_cursor)

    def list_all_application_projects(self, name: str) -> list[ApplicationProject]:
        """Return all active projects for an application."""

        with self._session_factory() as session:
            self._application_row(session, name)
            rows = session.scalars(self._active_projects_statement(name)).all()
            return [self._project_from_row(row) for row in rows]

    def list_registered_projects(
        self,
        *,
        limit: int,
        skip: int,
        state: RegisteredProjectStateFilter,
    ) -> list[RegisteredProjectRecord]:
        """Return one offset page of database-registered projects."""

        with self._session_factory() as session:
            statement = select(ApplicationProjectRow).order_by(ApplicationProjectRow.project_name)
            if state == REGISTERED_PROJECT_STATE_ACTIVE:
                statement = statement.where(ApplicationProjectRow.state == PROJECT_STATE_ACTIVE)
            elif state == REGISTERED_PROJECT_STATE_DELETED:
                statement = statement.where(ApplicationProjectRow.state == PROJECT_STATE_DETACHED)
            rows = session.scalars(statement.offset(skip).limit(limit)).all()
            return [self._registered_project_from_row(row) for row in rows]

    def list_active_project_attachments_by_names(
        self,
        project_names: Sequence[str],
    ) -> list[ActiveProjectAttachment]:
        """Return active project attachments matching any supplied project names."""

        unique_names = sorted(set(project_names))
        if not unique_names:
            return []

        with self._session_factory() as session:
            statement = (
                select(ApplicationProjectRow)
                .where(
                    ApplicationProjectRow.project_name.in_(unique_names),
                    ApplicationProjectRow.state == PROJECT_STATE_ACTIVE,
                )
                .order_by(ApplicationProjectRow.project_name)
            )
            rows = session.scalars(statement).all()
            return [self._attachment_from_row(row) for row in rows]

    def get_application_project(self, name: str, project_name: str) -> ApplicationProject:
        """Return one active project attached to an application."""

        with self._session_factory() as session:
            self._application_row(session, name)
            row = self._active_project_row(session, name, project_name)
            return self._project_from_row(row)

    def allocate_project(
        self,
        name: str,
        *,
        project_exists: Callable[[str], bool],
        actor: str | None = None,
    ) -> ApplicationProject:
        """Reserve a unique generated project name and attach it transactionally."""

        with self._session_factory() as session, session.begin():
            self._application_row(session, name)
            sequence = self._sequence_row(session)
            for _ in range(MAX_ALLOCATION_ATTEMPTS):
                if sequence.last_allocated >= PROJECT_SEQUENCE_MAX:
                    message = "project sequence is exhausted"
                    raise ConflictError(message)

                sequence.last_allocated += 1
                project_name = generated_project_name(sequence.last_allocated)
                if project_exists(project_name) or self._project_name_exists(session, project_name):
                    continue

                row = ApplicationProjectRow(
                    application_name=name,
                    project_name=project_name,
                    managed=True,
                    state=PROJECT_STATE_ACTIVE,
                )
                session.add(row)
                self._record_audit_in_session(
                    session,
                    AuditEvent(
                        application_name=name,
                        action="project.attached",
                        payload={"project": project_name, "managed": True},
                        result=OPERATION_STATUS_SUCCEEDED,
                        actor=actor,
                    ),
                )
                try:
                    session.flush()
                except IntegrityError as error:
                    message = f"project {project_name!r} is already attached"
                    raise ConflictError(message) from error
                return self._project_from_row(row)

        message = "could not reserve project because the sequence is exhausted"
        raise ConflictError(message)

    def detach_project(
        self,
        name: str,
        project_name: str,
        *,
        actor: str | None = None,
    ) -> None:
        """Mark one active project attachment as detached."""

        with self._session_factory() as session, session.begin():
            self._application_row(session, name)
            row = self._active_project_row(session, name, project_name)
            row.state = PROJECT_STATE_DETACHED
            row.detached_at = utc_now()
            self._record_audit_in_session(
                session,
                AuditEvent(
                    application_name=name,
                    action="project.detached",
                    payload={"project": project_name, "managed": row.managed},
                    result=OPERATION_STATUS_SUCCEEDED,
                    actor=actor,
                ),
            )

    def create_operation_run(
        self,
        *,
        run_id: str | None = None,
        application_name: str,
        operation: str,
        payload: Mapping[str, Any],
    ) -> OperationRun:
        """Create a queued operation trace and audit event."""

        with self._session_factory() as session, session.begin():
            row = OperationRunRow(
                id=run_id or str(uuid4()),
                application_name=application_name,
                operation=operation,
                status=OPERATION_STATUS_QUEUED,
                payload=dict(payload),
            )
            session.add(row)
            self._record_audit_in_session(
                session,
                AuditEvent(
                    application_name=application_name,
                    action="operation.queued",
                    payload={"runId": row.id, "operation": operation},
                    result=OPERATION_STATUS_QUEUED,
                ),
            )
            try:
                session.flush()
            except IntegrityError as error:
                message = f"operation run {row.id!r} already exists"
                raise ConflictError(message) from error
            return self._run_from_row(row)

    def get_operation_run(self, run_id: str) -> OperationRun:
        """Return one asynchronous operation run."""

        with self._session_factory() as session:
            return self._run_from_row(self._operation_run_row(session, run_id))

    def mark_operation_dispatched(
        self,
        run_id: str,
        *,
        celery_task_id: str,
    ) -> OperationRun:
        """Persist the Celery task id assigned to an operation."""

        with self._session_factory() as session, session.begin():
            row = self._operation_run_row(session, run_id)
            row.celery_task_id = celery_task_id
            session.flush()
            return self._run_from_row(row)

    def start_operation_run(self, run_id: str) -> OperationRun:
        """Mark one operation trace as running."""

        with self._session_factory() as session, session.begin():
            row = self._operation_run_row(session, run_id)
            self._ensure_operation_transition(row.status, OPERATION_STATUS_RUNNING, run_id)
            row.status = OPERATION_STATUS_RUNNING
            row.worker_started_at = utc_now()
            self._record_audit_in_session(
                session,
                AuditEvent(
                    application_name=row.application_name,
                    action="operation.started",
                    payload={"runId": run_id, "operation": row.operation},
                    result=OPERATION_STATUS_RUNNING,
                ),
            )
            session.flush()
            return self._run_from_row(row)

    def finish_operation_run(
        self,
        run_id: str,
        *,
        status: str,
        message: str | None,
        result: Mapping[str, Any] | None = None,
    ) -> OperationRun:
        """Finish an operation trace and record its audit event."""

        with self._session_factory() as session, session.begin():
            row = self._operation_run_row(session, run_id)
            self._ensure_operation_transition(row.status, status, run_id)
            row.status = status
            row.message = message
            row.result = dict(result) if result is not None else None
            row.finished_at = utc_now()
            self._record_audit_in_session(
                session,
                AuditEvent(
                    application_name=row.application_name,
                    action="operation.finished",
                    payload={"runId": run_id, "operation": row.operation},
                    result=status,
                    error=message if status == OPERATION_STATUS_FAILED else None,
                ),
            )
            session.flush()
            return self._run_from_row(row)

    def set_allocation_sequence(self, last_allocated: int) -> None:
        """Set the project allocation sequence for tests or administrative repair."""

        with self._session_factory() as session, session.begin():
            sequence = session.get(ProjectAllocationSequenceRow, SEQUENCE_SINGLETON_ID)
            if sequence is None:
                sequence = ProjectAllocationSequenceRow(id=SEQUENCE_SINGLETON_ID)
                session.add(sequence)
            sequence.last_allocated = last_allocated

    def _application_row(self, session: Session, name: str) -> ApplicationRow:
        """Load an application row or raise a domain not-found error."""

        row = session.get(ApplicationRow, name)
        if row is None:
            message = f"application {name!r} was not found"
            raise NotFoundError(message)
        return row

    def _application_record(self, session: Session, row: ApplicationRow) -> ApplicationRecord:
        """Convert an application row into the repository port record."""

        return ApplicationRecord(
            name=row.name,
            env=row.env,
            display_name=row.display_name,
            quota_hard=dict(row.quota_hard),
            status=row.status,
            project_count=self._active_project_count(session, row.name),
        )

    def _active_project_count(self, session: Session, application_name: str) -> int:
        """Count active projects attached to an application."""

        statement = (
            select(func.count())
            .select_from(ApplicationProjectRow)
            .where(
                ApplicationProjectRow.application_name == application_name,
                ApplicationProjectRow.state == PROJECT_STATE_ACTIVE,
            )
        )
        return int(session.scalar(statement) or 0)

    def _active_projects_statement(
        self, application_name: str
    ) -> Select[tuple[ApplicationProjectRow]]:
        """Build the ordered active-projects query for an application."""

        return (
            select(ApplicationProjectRow)
            .where(
                ApplicationProjectRow.application_name == application_name,
                ApplicationProjectRow.state == PROJECT_STATE_ACTIVE,
            )
            .order_by(ApplicationProjectRow.project_name)
        )

    def _active_project_row(
        self,
        session: Session,
        application_name: str,
        project_name: str,
    ) -> ApplicationProjectRow:
        """Load an active project attachment or raise a domain not-found error."""

        statement = select(ApplicationProjectRow).where(
            ApplicationProjectRow.application_name == application_name,
            ApplicationProjectRow.project_name == project_name,
            ApplicationProjectRow.state == PROJECT_STATE_ACTIVE,
        )
        row = session.scalar(statement)
        if row is None:
            message = f"project {project_name!r} is not attached to {application_name!r}"
            raise NotFoundError(message)
        return row

    def _operation_run_row(self, session: Session, run_id: str) -> OperationRunRow:
        """Load an operation run row or raise a domain not-found error."""

        row = session.get(OperationRunRow, run_id)
        if row is None:
            message = f"operation run {run_id!r} was not found"
            raise NotFoundError(message)
        return row

    def _ensure_operation_transition(
        self,
        current_status: str,
        next_status: str,
        run_id: str,
    ) -> None:
        """Reject out-of-order operation run status transitions."""

        if operation_transition_allowed(current_status, next_status):
            return

        message = (
            f"operation run {run_id!r} cannot transition from {current_status!r} to {next_status!r}"
        )
        raise ConflictError(message)

    def _sequence_row(self, session: Session) -> ProjectAllocationSequenceRow:
        """Load and lock the singleton project allocation sequence row."""

        statement = (
            select(ProjectAllocationSequenceRow)
            .where(ProjectAllocationSequenceRow.id == SEQUENCE_SINGLETON_ID)
            .with_for_update()
        )
        sequence = session.scalar(statement)
        if sequence is None:
            try:
                with session.begin_nested():
                    session.add(
                        ProjectAllocationSequenceRow(
                            id=SEQUENCE_SINGLETON_ID,
                            last_allocated=0,
                        ),
                    )
            except IntegrityError:
                pass
            sequence = session.scalar(statement)
            if sequence is None:
                message = "project sequence could not be initialized"
                raise ConflictError(message)
        return sequence

    def _project_name_exists(self, session: Session, project_name: str) -> bool:
        """Return whether a project name has ever been reserved in the database."""

        statement = select(ApplicationProjectRow.id).where(
            ApplicationProjectRow.project_name == project_name,
        )
        return session.scalar(statement) is not None

    def _project_from_row(self, row: ApplicationProjectRow) -> ApplicationProject:
        """Convert a project row into the public application project model."""

        return ApplicationProject(name=row.project_name, managed=row.managed)

    def _registered_project_from_row(
        self,
        row: ApplicationProjectRow,
    ) -> RegisteredProjectRecord:
        """Convert a project row into a global inventory record."""

        return RegisteredProjectRecord(
            application_name=row.application_name,
            project_name=row.project_name,
            managed=row.managed,
            state=row.state,
        )

    def _attachment_from_row(self, row: ApplicationProjectRow) -> ActiveProjectAttachment:
        """Convert a project row into a diagnostic database attachment."""

        return ActiveProjectAttachment(
            application_name=row.application_name,
            project_name=row.project_name,
            managed=row.managed,
        )

    def _run_from_row(self, row: OperationRunRow) -> OperationRun:
        """Convert an operation row into the repository port record."""

        return OperationRun(
            id=row.id,
            application_name=row.application_name,
            operation=row.operation,
            status=row.status,
            payload=dict(row.payload),
            result=dict(row.result) if row.result is not None else None,
            celery_task_id=row.celery_task_id,
            message=row.message,
            queued_at=row.started_at,
            worker_started_at=row.worker_started_at,
            finished_at=row.finished_at,
        )

    def _record_audit_in_session(
        self,
        session: Session,
        event: AuditEvent,
    ) -> None:
        """Append an audit event using the caller's active session."""

        session.add(
            AuditEventRow(
                application_name=event.application_name,
                action=event.action,
                actor=event.actor,
                payload=event.payload,
                result=event.result,
                error=event.error,
            ),
        )
