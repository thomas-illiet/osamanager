from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from osamanager.application.statuses import (
    APPLICATION_STATUS_PENDING,
    OPERATION_STATUS_QUEUED,
    PROJECT_STATE_ACTIVE,
)


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp for ORM defaults."""

    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Base class for OSAManager database models."""


json_variant = JSON().with_variant(JSONB, "postgresql")


class ApplicationRow(Base):
    """Persisted application source of truth."""

    __tablename__ = "applications"

    name: Mapped[str] = mapped_column(String(50), primary_key=True)
    env: Mapped[str] = mapped_column(String(63), nullable=False)
    display_name: Mapped[str | None] = mapped_column(String(120))
    quota_hard: Mapped[dict[str, str]] = mapped_column(json_variant, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=APPLICATION_STATUS_PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
    )

    projects: Mapped[list[ApplicationProjectRow]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
    )


class ApplicationProjectRow(Base):
    """Project attachment owned by one application."""

    __tablename__ = "application_projects"
    __table_args__ = (
        UniqueConstraint("project_name", name="uq_application_projects_project_name"),
        Index("ix_application_projects_application_project", "application_name", "project_name"),
        Index("ix_application_projects_application_state", "application_name", "state"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    application_name: Mapped[str] = mapped_column(
        ForeignKey("applications.name", ondelete="CASCADE"),
        nullable=False,
    )
    project_name: Mapped[str] = mapped_column(String(63), nullable=False)
    managed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default=PROJECT_STATE_ACTIVE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    detached_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    application: Mapped[ApplicationRow] = relationship(back_populates="projects")


class ProjectAllocationSequenceRow(Base):
    """Singleton global project allocation cursor."""

    __tablename__ = "project_sequence"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_project_sequence_singleton"),
        CheckConstraint("last_allocated >= 0", name="ck_project_sequence_non_negative"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    last_allocated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
    )


class AuditEventRow(Base):
    """Immutable audit event."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_application_created", "application_name", "created_at"),
        Index("ix_audit_events_action_created", "action", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False).with_variant(String(36), "sqlite"),
        primary_key=True,
        default=lambda: str(uuid4()),
    )
    application_name: Mapped[str | None] = mapped_column(String(50))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    actor: Mapped[str | None] = mapped_column(String(255))
    payload: Mapped[dict[str, object]] = mapped_column(json_variant, nullable=False)
    result: Mapped[str] = mapped_column(String(32), nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class OperationRunRow(Base):
    """Traceable asynchronous operation run."""

    __tablename__ = "reconciliation_runs"
    __table_args__ = (
        Index("ix_reconciliation_runs_application_started", "application_name", "started_at"),
    )

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False).with_variant(String(36), "sqlite"),
        primary_key=True,
        default=lambda: str(uuid4()),
    )
    application_name: Mapped[str] = mapped_column(String(50), nullable=False)
    operation: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=OPERATION_STATUS_QUEUED)
    payload: Mapped[dict[str, object]] = mapped_column(json_variant, nullable=False, default=dict)
    result: Mapped[dict[str, object] | None] = mapped_column(json_variant)
    celery_task_id: Mapped[str | None] = mapped_column(String(255))
    message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    worker_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
