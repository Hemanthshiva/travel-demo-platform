"""HTTP client for Auth access-token introspection."""

from uuid import UUID

import httpx
from pydantic import BaseModel

from ..core.circuit_breaker import CircuitBreaker, CircuitOpen
from ..core.errors import AuthServiceUnavailable, InvalidAccessToken


class TokenValidationResponse(BaseModel):
    """Identity projection returned by Auth token introspection."""

    user_id: UUID


class AuthServiceClient:
    """Reject revoked sessions without reading Auth-owned database tables."""

    def __init__(self, base_url: str, client: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = client
        self._breaker = CircuitBreaker()

    async def validate_access_token(self, token: str, correlation_id: str) -> UUID:
        """Return token subject after Auth confirms the session remains active."""
        try:
            self._breaker.before_call()
            response = await self._client.get(
                f"{self._base_url}/api/v1/auth/token/introspect",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-Correlation-ID": correlation_id,
                },
            )
        except httpx.RequestError, CircuitOpen:
            self._breaker.record_failure()
            raise AuthServiceUnavailable from None
        if response.status_code == 401:
            self._breaker.record_success()
            raise InvalidAccessToken
        if response.status_code != 200:
            self._breaker.record_failure()
            raise AuthServiceUnavailable
        try:
            user_id = TokenValidationResponse.model_validate(response.json()).user_id
        except ValueError, TypeError:
            self._breaker.record_failure()
            raise AuthServiceUnavailable from None
        self._breaker.record_success()
        return user_id

    async def check_ready(self) -> bool:
        """Check Auth readiness and update circuit state."""
        try:
            self._breaker.before_call()
            response = await self._client.get(f"{self._base_url}/health/ready")
        except httpx.RequestError, CircuitOpen:
            self._breaker.record_failure()
            return False
        if response.status_code == 200:
            self._breaker.record_success()
            return True
        self._breaker.record_failure()
        return False
