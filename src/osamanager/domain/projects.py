from collections.abc import Sequence
from typing import Protocol

from osamanager.constants import APPLICATION_LABEL
from osamanager.domain.errors import ConflictError


class NamedProject(Protocol):
    """Minimal project shape required for duplicate-name checks."""

    name: str


class ProjectOwnership(Protocol):
    """Minimal project shape required for ownership checks."""

    name: str
    labels: dict[str, str]


def ensure_unique_projects(projects: Sequence[NamedProject]) -> None:
    """Ensure a project is not declared more than once in the same application."""

    seen: set[str] = set()
    for project in projects:
        if project.name in seen:
            message = f"project {project.name!r} is declared more than once"
            raise ConflictError(message)
        seen.add(project.name)


def ensure_project_available(project: ProjectOwnership, application_name: str) -> None:
    """Ensure a project is unowned or already belongs to the given application."""

    owner = project.labels.get(APPLICATION_LABEL)
    if owner and owner != application_name:
        message = f"project {project.name!r} already belongs to application {owner!r}"
        raise ConflictError(message)
