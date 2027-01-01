"""Small process-local circuit breaker for synchronous HTTP dependencies."""

from time import monotonic


class CircuitOpen(Exception):
    """Raised while a dependency circuit is open and its cooldown is active."""


class CircuitBreaker:
    """Open after repeated failures and automatically probe after cooldown."""

    def __init__(self, threshold: int = 3, reset_seconds: float = 30.0) -> None:
        self._threshold = threshold
        self._reset_seconds = reset_seconds
        self._failures = 0
        self._opened_at: float | None = None

    def before_call(self) -> None:
        """Reject calls during cooldown; allow one probe after expiry."""
        if self._opened_at is None:
            return
        if monotonic() - self._opened_at < self._reset_seconds:
            raise CircuitOpen
        self._opened_at = None
        self._failures = 0

    def record_success(self) -> None:
        """Close and reset after any successful dependency response."""
        self._failures = 0
        self._opened_at = None

    def record_failure(self) -> None:
        """Count a connection/server failure and open at the configured limit."""
        self._failures += 1
        if self._failures >= self._threshold and self._opened_at is None:
            self._opened_at = monotonic()
