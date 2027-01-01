"""Authentication and persistence dependencies for payment routes."""

from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..clients.auth_service import (
    AuthServiceClient,
    AuthServiceUnavailable,
    InvalidAccessToken,
)
from ..core.config import get_settings
from ..core.security import decode_user_access_token
from ..db.session import get_session

_bearer_scheme = HTTPBearer(auto_error=False)
SessionDependency = Annotated[Session, Depends(get_session)]


async def get_current_user_id(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    request: Request,
) -> UUID:
    """Validate the JWT locally and ask Auth to reject revoked sessions."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": "Authentication is required."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_id = decode_user_access_token(credentials.credentials, get_settings())
    except jwt.PyJWTError, TypeError, ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHORIZED",
                "message": "Invalid or expired access token.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    auth_client: AuthServiceClient = request.app.state.auth_service_client
    try:
        validated_user_id = await auth_client.validate_access_token(
            credentials.credentials, request.state.correlation_id
        )
    except InvalidAccessToken:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHORIZED",
                "message": "Invalid or expired access token.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        ) from None
    except AuthServiceUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "DEPENDENCY_UNAVAILABLE",
                "message": "The authentication service is not available.",
            },
        ) from None
    if validated_user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHORIZED",
                "message": "Invalid or expired access token.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id
