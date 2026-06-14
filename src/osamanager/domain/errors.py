from dataclasses import dataclass


@dataclass(slots=True)
class ServiceError(Exception):
    """Base exception carrying the HTTP status and public message for API clients."""

    status_code: int
    message: str


class ConflictError(ServiceError):
    """Raised when a request conflicts with an existing application state."""

    def __init__(self, message: str) -> None:
        """Create a 409 Conflict domain error."""

        super().__init__(status_code=409, message=message)


class NotFoundError(ServiceError):
    """Raised when an application or declared child resource cannot be found."""

    def __init__(self, message: str) -> None:
        """Create a 404 Not Found domain error."""

        super().__init__(status_code=404, message=message)
