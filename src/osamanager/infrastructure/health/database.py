from collections.abc import Callable
from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.orm import Session

from osamanager.application.models import DependencyHealthCheck
from osamanager.infrastructure.health.common import (
    default_alembic_config_path,
    error,
    ok,
    safe_error_message,
)

DATABASE_CHECK = "database"
DATABASE_SCHEMA_CHECK = "databaseSchema"


def check_database(
    session_factory_provider: Callable[[], Callable[[], Session]],
) -> DependencyHealthCheck:
    """Verify that SQLAlchemy can execute a trivial query."""

    try:
        session_factory = session_factory_provider()
        with session_factory() as session:
            result = session.execute(text("SELECT 1")).scalar_one()
    except Exception as error_:  # noqa: BLE001
        return error(safe_error_message(error_))

    if result != 1:
        return error("unexpected SELECT 1 result")
    return ok()


def check_database_schema(
    session_factory_provider: Callable[[], Callable[[], Session]],
    *,
    alembic_config_path: Path | None = None,
) -> DependencyHealthCheck:
    """Compare the database Alembic revision with the repository head."""

    try:
        session_factory = session_factory_provider()
        head_revision = _head_revision(alembic_config_path)
        with session_factory() as session:
            current_revision = _current_revision(session)
    except Exception as error_:  # noqa: BLE001
        return error(safe_error_message(error_))

    details = {"current": current_revision, "head": head_revision}
    if current_revision != head_revision:
        return error("database schema revision mismatch", details=details)
    return ok(details=details)


def _head_revision(alembic_config_path: Path | None) -> str | None:
    """Return the expected Alembic head revision from the repository scripts."""

    config = Config(str(alembic_config_path or default_alembic_config_path()))
    script = ScriptDirectory.from_config(config)
    return script.get_current_head()


def _current_revision(session: Session) -> str | None:
    """Return the current Alembic revision recorded in the database."""

    context = MigrationContext.configure(session.connection())
    return context.get_current_revision()
