import pytest

from osamanager.application.models import ApplicationProject
from osamanager.application.ports import ProjectInfo
from osamanager.constants import APPLICATION_LABEL
from osamanager.domain.errors import ConflictError
from osamanager.domain.naming import generated_project_name, is_generated_project_name
from osamanager.domain.projects import ensure_project_available, ensure_unique_projects
from osamanager.domain.scope import ensure_managed_project_in_scope, ensure_project_name_in_scope


def test_unique_projects_rejects_duplicates() -> None:
    """Verify duplicate application project names are rejected."""

    projects = [
        ApplicationProject(name="ns00000001", managed=True),
        ApplicationProject(name="ns00000001", managed=False),
    ]

    with pytest.raises(ConflictError):
        ensure_unique_projects(projects)


def test_generated_project_names_use_fixed_scope() -> None:
    """Verify generated project names use the non-configurable ns scope."""

    assert generated_project_name(1) == "ns00000001"


def test_generated_project_name_detection_is_strict() -> None:
    """Verify only positive fixed-width generated project names are detected."""

    assert is_generated_project_name("ns00000001")
    assert is_generated_project_name("ns99999999")
    assert not is_generated_project_name("ns00000000")
    assert not is_generated_project_name("ns0000001")
    assert not is_generated_project_name("ns000000001")
    assert not is_generated_project_name("billing-prod")
    assert not is_generated_project_name("ns0000000a")


def test_scope_rejects_legacy_or_out_of_scope_projects() -> None:
    """Verify invalid stored project attachments are rejected before reconciliation."""

    with pytest.raises(ConflictError, match="outside OSAManager scope"):
        ensure_project_name_in_scope("billing-prod")

    with pytest.raises(ConflictError, match="legacy external project"):
        ensure_managed_project_in_scope(ApplicationProject(name="ns00000001", managed=False))


def test_project_available_allows_unowned_or_same_owner() -> None:
    """Verify unowned or same-owner projects are available."""

    ensure_project_available(ProjectInfo("shared", labels={}, annotations={}), "billing")
    ensure_project_available(
        ProjectInfo(
            "ns00000001",
            labels={APPLICATION_LABEL: "billing"},
            annotations={},
        ),
        "billing",
    )


def test_project_available_rejects_different_owner() -> None:
    """Verify projects owned by another application are rejected."""

    project = ProjectInfo(
        "shared-dev",
        labels={APPLICATION_LABEL: "other-app"},
        annotations={},
    )

    with pytest.raises(ConflictError):
        ensure_project_available(project, "billing")
