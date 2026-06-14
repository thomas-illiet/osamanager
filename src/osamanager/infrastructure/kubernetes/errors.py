from dataclasses import dataclass
from typing import NoReturn

from kubernetes.client import ApiException

HTTP_CLIENT_ERROR_MIN = 400
HTTP_SERVER_ERROR_MAX = 599
HTTP_BAD_GATEWAY = 502
HTTP_NOT_FOUND = 404
HTTP_CONFLICT = 409


@dataclass(slots=True)
class KubernetesApiError(Exception):
    """Normalized Kubernetes client error returned to upper application layers."""

    status_code: int
    reason: str
    body: str | None = None

    @property
    def message(self) -> str:
        """Return a readable message combining Kubernetes reason and body."""

        if self.body:
            return f"{self.reason}: {self.body}"
        return self.reason

    @property
    def public_message(self) -> str:
        """Return a client-safe message without upstream response bodies."""

        return self.reason

    @property
    def http_status_code(self) -> int:
        """Return a client-safe HTTP status for the upstream Kubernetes error."""

        if HTTP_CLIENT_ERROR_MIN <= self.status_code <= HTTP_SERVER_ERROR_MAX:
            return self.status_code
        return HTTP_BAD_GATEWAY

    @property
    def is_not_found(self) -> bool:
        """Tell whether the Kubernetes API reported a 404 response."""

        return self.status_code == HTTP_NOT_FOUND

    @property
    def is_conflict(self) -> bool:
        """Tell whether the Kubernetes API reported a resourceVersion conflict."""

        return self.status_code == HTTP_CONFLICT


def raise_kubernetes_error(error: ApiException) -> NoReturn:
    """Convert a Kubernetes SDK ApiException into the project error type."""

    raise KubernetesApiError(
        status_code=error.status or 500,
        reason=error.reason or "Kubernetes API error",
        body=error.body,
    ) from error
