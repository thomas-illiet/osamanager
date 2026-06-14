import re
from pathlib import Path
from typing import Any

from osamanager.application.models import DeepHealthResponse, DependencyHealthCheck

SECRET_IN_URL_PATTERN = re.compile(r"://([^:/@\s]+):([^@\s]+)@")
PASSWORD_FIELD_PATTERN = re.compile(r"(?i)(password=)[^,\s]+")
MAX_ERROR_MESSAGE_LENGTH = 180


def deep_health_response(checks: dict[str, DependencyHealthCheck]) -> DeepHealthResponse:
    """Build the overall deep health response from dependency checks."""

    status = "ok" if all(check.status == "ok" for check in checks.values()) else "error"
    return DeepHealthResponse(status=status, checks=checks)


def ok(*, details: dict[str, Any] | None = None) -> DependencyHealthCheck:
    """Return a successful dependency check."""

    return DependencyHealthCheck(status="ok", details=details)


def error(message: str, *, details: dict[str, Any] | None = None) -> DependencyHealthCheck:
    """Return a failed dependency check."""

    return DependencyHealthCheck(status="error", message=message, details=details)


def skipped(message: str) -> DependencyHealthCheck:
    """Return a skipped dependency check."""

    return DependencyHealthCheck(status="skipped", message=message)


def default_alembic_config_path() -> Path:
    """Find the project Alembic configuration from source or runtime working directory."""

    for parent in Path(__file__).resolve().parents:
        candidate = parent / "alembic.ini"
        if candidate.exists():
            return candidate
    return Path.cwd() / "alembic.ini"


def safe_error_message(error_: object) -> str:
    """Return a short diagnostic message without URL credentials."""

    message = str(error_) or type(error_).__name__
    message = SECRET_IN_URL_PATTERN.sub(r"://\1:***@", message)
    message = PASSWORD_FIELD_PATTERN.sub(r"\1***", message)
    if len(message) > MAX_ERROR_MESSAGE_LENGTH:
        return f"{message[: MAX_ERROR_MESSAGE_LENGTH - 3]}..."
    return message
