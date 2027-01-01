"""HTTP client for Auth Service access-token introspection."""

from uuid import UUID

import httpx
from pydantic import BaseModel


class TokenValidationResponse(BaseModel):
    """Minimal validated identity returned from Auth Service."""

    user_id: UUID


class InvalidAccessToken(Exception):
    """Raised when Auth Service reports an invalid access token."""


class AuthServiceUnavailable(Exception):
    """Raised when Auth Service cannot validate an access token."""


class AuthServiceClient:
    """Reject revoked sessions without querying Auth-owned tables."""

    def __init__(self, base_url: str, http_client: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._http_client = http_client

    async def validate_access_token(
        self, token: str, correlation_id: str | None = None
    ) -> UUID:
        """Return token subject after Auth confirms its session remains active."""
        headers = {"Authorization": f"Bearer {token}"}
        if correlation_id is not None:
            headers["X-Correlation-ID"] = correlation_id
        try:
            response = await self._http_client.get(
                f"{self._base_url}/api/v1/auth/token/introspect",
                headers=headers,
            )
        except httpx.RequestError:
            raise AuthServiceUnavailable from None
        if response.status_code == 401:
            raise InvalidAccessToken
        if response.status_code != 200:
            raise AuthServiceUnavailable
        try:
            return TokenValidationResponse.model_validate(response.json()).user_id
        except ValueError, TypeError:
            raise AuthServiceUnavailable from None

    async def check_ready(self) -> bool:
        """Check that Auth can serve token-validation requests."""
        try:
            response = await self._http_client.get(f"{self._base_url}/health/ready")
        except httpx.RequestError:
            return False
        return response.status_code == 200
