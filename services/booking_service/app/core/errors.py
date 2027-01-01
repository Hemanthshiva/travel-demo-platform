"""Safe domain and integration errors used by Booking Service."""


class BookingError(Exception):
    """Expected API failure represented by a safe error code and status."""

    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class AuthServiceUnavailable(Exception):
    """Auth could not validate an access token or readiness probe."""


class InvalidAccessToken(Exception):
    """Auth rejected an access token or its refresh session."""


class DependencyUnavailable(Exception):
    """A required service returned an unavailable or invalid response."""
