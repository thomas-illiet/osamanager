import logging

import uvicorn

from osamanager.api import create_app

HEALTHCHECK_PATH = "/health"
UVICORN_ACCESS_LOG_PATH_INDEX = 2
UVICORN_ACCESS_LOGGER = "uvicorn.access"


class HealthAccessLogFilter(logging.Filter):
    """Suppress noisy liveness probe access logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Return whether one Uvicorn access log record should be emitted."""

        if not isinstance(record.args, tuple) or len(record.args) <= UVICORN_ACCESS_LOG_PATH_INDEX:
            return True

        request_path = record.args[UVICORN_ACCESS_LOG_PATH_INDEX]
        if not isinstance(request_path, str):
            return True

        return request_path.split("?", maxsplit=1)[0] != HEALTHCHECK_PATH


def configure_uvicorn_access_logging() -> None:
    """Configure Uvicorn access logging for the API process."""

    access_logger = logging.getLogger(UVICORN_ACCESS_LOGGER)
    has_health_filter = any(
        isinstance(log_filter, HealthAccessLogFilter) for log_filter in access_logger.filters
    )
    if not has_health_filter:
        access_logger.addFilter(HealthAccessLogFilter())


configure_uvicorn_access_logging()
app = create_app()


def main() -> None:
    """Run the OSAManager API with uvicorn for local development."""

    uvicorn.run("osamanager.main:app", host="127.0.0.1", port=8000, reload=False)
