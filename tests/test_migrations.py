import ast
import importlib
from pathlib import Path

import sqlalchemy as sa

ALEMBIC_VERSION_NUM_MAX_LENGTH = 32
MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations" / "versions"


def test_migration_revision_ids_fit_alembic_version_table() -> None:
    """Verify revision ids fit Alembic's default version_num column."""

    revisions = {
        migration_path.name: _string_assignment(migration_path, "revision")
        for migration_path in MIGRATIONS_DIR.glob("*.py")
        if migration_path.name != "__init__.py"
    }

    assert len(set(revisions.values())) == len(revisions)
    for migration_name, revision in revisions.items():
        assert len(revision) <= ALEMBIC_VERSION_NUM_MAX_LENGTH, migration_name


class RecordingMigrationOp:
    """Alembic op fake that records table creation operations."""

    def __init__(self) -> None:
        """Initialize recorded migration operations."""

        self.created_tables: list[tuple[str, tuple[object, ...], dict[str, object]]] = []

    def create_table(self, table_name: str, *elements: object, **kwargs: object) -> None:
        """Record a create-table operation."""

        self.created_tables.append((table_name, elements, kwargs))

    def create_index(self, *_args: object, **_kwargs: object) -> None:
        """Ignore index creation for table-shape assertions."""


def test_initial_migration_creates_application_env_as_required() -> None:
    """Verify the reset initial migration includes the mandatory env column."""

    migration = importlib.import_module("migrations.versions.bbd3821dc6eb_v1_0_0")
    recorder = RecordingMigrationOp()
    original_op = migration.op
    migration.op = recorder

    try:
        migration.upgrade()
    finally:
        migration.op = original_op

    applications_table = next(
        elements
        for table_name, elements, _kwargs in recorder.created_tables
        if table_name == "applications"
    )
    env_column = next(
        element
        for element in applications_table
        if isinstance(element, sa.Column) and element.name == "env"
    )

    assert env_column.nullable is False
    assert isinstance(env_column.type, sa.String)
    assert env_column.type.length == 63


def _string_assignment(path: Path, name: str) -> str:
    """Return the literal string assigned to a module-level name."""

    module = ast.parse(path.read_text())
    for statement in module.body:
        if not isinstance(statement, ast.AnnAssign):
            continue
        target = statement.target
        if isinstance(target, ast.Name) and target.id == name and statement.value is not None:
            value = ast.literal_eval(statement.value)
            if isinstance(value, str):
                return value
    message = f"{path.name} does not define {name!r} as a string literal"
    raise AssertionError(message)
