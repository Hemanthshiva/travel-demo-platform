"""HTTP client for Auth Service access-token introspection."""

from uuid import UUID

import httpx
from pydantic import BaseModel


class TokenValidationResponse(BaseModel):
    """Minimal validated identity returned from Auth Service."""

    user_id: UUID


class InvalidAccessToken(Exception):
    """Raised when Auth Service reports that the access token is invalid."""


class AuthServiceUnavailable(Exception):
    """Raised when Auth Service cannot validate the token."""


class AuthServiceClient:
    """Validate access-token status without querying Auth-owned tables."""

    def __init__(self, base_url: str, http_client: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._http_client = http_client

    async def validate_access_token(self, token: str) -> UUID:
        """Return token subject after Auth confirms its refresh session is active."""
        try:
            response = await self._http_client.get(
                f"{self._base_url}/api/v1/auth/token/introspect",
                headers={"Authorization": f"Bearer {token}"},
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
