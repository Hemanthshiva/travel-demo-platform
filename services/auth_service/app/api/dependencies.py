"""Authentication and role authorization dependencies."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from services.auth_service.app.core.config import get_settings
from services.auth_service.app.core.security import decode_access_token
from services.auth_service.app.db.models import RefreshToken, User, UserRole
from services.auth_service.app.db.session import get_session

_bearer_scheme = HTTPBearer(auto_error=False)
SessionDependency = Annotated[Session, Depends(get_session)]


def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)
    ],
    session: SessionDependency,
) -> User:
    """Decode the bearer token and resolve its active user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHORIZED", "message": "Authentication is required."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        claims = decode_access_token(credentials.credentials, get_settings())
        subject = claims.get("sub")
        role_claim = claims.get("role")
        session_claim = claims.get("sid")
        if (
            not isinstance(subject, str)
            or not isinstance(role_claim, str)
            or not isinstance(session_claim, str)
        ):
            raise ValueError("Invalid access-token claims")
        user_id = UUID(subject)
        session_id = UUID(session_claim)
        role = UserRole(role_claim)
    except jwt.PyJWTError, KeyError, TypeError, ValueError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHORIZED",
                "message": "Invalid or expired access token.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    refresh_session = session.scalar(
        select(RefreshToken).where(
            RefreshToken.id == session_id,
            RefreshToken.user_id == user_id,
        )
    )
    now = datetime.now(UTC)
    expires_at = refresh_session.expires_at if refresh_session is not None else None
    if expires_at is not None and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if (
        refresh_session is None
        or refresh_session.revoked_at is not None
        or expires_at is None
        or expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHORIZED",
                "message": "Invalid or expired access token.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = session.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active or user.role != role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHORIZED",
                "message": "Invalid or expired access token.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def requires_role(*roles: UserRole | str) -> Callable[..., User]:
    """Build a dependency that permits only users with one of the given roles."""
    allowed_roles = {UserRole(role) for role in roles}

    def role_dependency(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={"code": "FORBIDDEN", "message": "You do not have permission."},
            )
        return current_user

    return role_dependency
