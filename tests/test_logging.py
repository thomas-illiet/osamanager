import logging

from osamanager.main import HealthAccessLogFilter


def _access_record(path: str) -> logging.LogRecord:
    """Build a Uvicorn-style access log record for one request path."""

    return logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=0,
        msg='%s - "%s %s HTTP/%s" %d',
        args=("127.0.0.1:59148", "GET", path, "1.1", 200),
        exc_info=None,
    )


def test_health_access_log_filter_suppresses_liveness_probe() -> None:
    """Verify liveness probes do not spam API access logs."""

    log_filter = HealthAccessLogFilter()

    assert not log_filter.filter(_access_record("/health"))
    assert not log_filter.filter(_access_record("/health?from=probe"))


def test_health_access_log_filter_keeps_other_requests() -> None:
    """Verify non-liveness requests remain visible in access logs."""

    log_filter = HealthAccessLogFilter()

    assert log_filter.filter(_access_record("/health/deep"))
    assert log_filter.filter(_access_record("/applications"))
