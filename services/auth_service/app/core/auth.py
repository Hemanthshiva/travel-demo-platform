"""Database-backed user registration and token lifecycle operations."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from services.auth_service.app.core.config import Settings
from services.auth_service.app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from services.auth_service.app.db.models import RefreshToken, User, UserRole
from services.auth_service.app.schemas.auth import RegisterRequest


class AuthError(Exception):
    """An expected authentication failure safe to return to API clients."""

    code: str
    message: str
    status_code: int

    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _issue_token_pair(
    user: User, session: Session, settings: Settings
) -> tuple[str, str]:
    refresh_token = create_refresh_token()
    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days),
    )
    session.add(refresh_record)
    session.flush()
    access_token = create_access_token(user.id, user.role, refresh_record.id, settings)
    return access_token, refresh_token


def register_user(
    request: RegisterRequest, session: Session, settings: Settings
) -> tuple[User, str, str]:
    """Create a customer account and its initial token pair."""
    existing_user = session.scalar(select(User).where(User.email == request.email))
    if existing_user is not None:
        raise AuthError("CONFLICT", "An account with this email already exists.", 409)

    user = User(
        email=str(request.email),
        password_hash=hash_password(request.password),
        first_name=request.first_name,
        last_name=request.last_name,
        role=UserRole.CUSTOMER,
        is_active=True,
    )
    session.add(user)
    session.flush()
    access_token, refresh_token = _issue_token_pair(user, session, settings)
    session.commit()
    session.refresh(user)
    return user, access_token, refresh_token


def login_user(
    email: str, password: str, session: Session, settings: Settings
) -> tuple[User, str, str]:
    """Verify credentials and issue a new token pair."""
    user = session.scalar(select(User).where(User.email == email))
    if (
        user is None
        or not user.is_active
        or not verify_password(password, user.password_hash)
    ):
        raise AuthError("UNAUTHORIZED", "Email or password is incorrect.", 401)

    access_token, refresh_token = _issue_token_pair(user, session, settings)
    session.commit()
    return user, access_token, refresh_token


def rotate_refresh_token(
    raw_token: str, session: Session, settings: Settings
) -> tuple[User, str, str]:
    """Validate and atomically revoke/replace a refresh token."""
    token_hash = hash_refresh_token(raw_token)
    token_record = session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )
    now = datetime.now(UTC)
    if token_record is None:
        raise AuthError("UNAUTHORIZED", "Refresh token is invalid.", 401)
    if token_record.revoked_at is not None:
        _ = session.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == token_record.user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        session.commit()
        raise AuthError("UNAUTHORIZED", "Refresh token reuse was detected.", 401)

    expires_at = token_record.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at <= now:
        token_record.revoked_at = now
        session.commit()
        raise AuthError("UNAUTHORIZED", "Refresh token has expired.", 401)

    user = session.scalar(select(User).where(User.id == token_record.user_id))
    if user is None or not user.is_active:
        token_record.revoked_at = now
        session.commit()
        raise AuthError("UNAUTHORIZED", "Refresh token is invalid.", 401)

    token_record.revoked_at = now
    access_token, refresh_token = _issue_token_pair(user, session, settings)
    session.flush()
    replacement = session.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(refresh_token)
        )
    )
    if replacement is None:
        raise RuntimeError("Replacement refresh token was not persisted")
    token_record.replaced_by_token_id = replacement.id
    session.commit()
    return user, access_token, refresh_token


def revoke_refresh_token(raw_token: str, session: Session) -> None:
    """Revoke the session identified by possession of its opaque refresh token."""
    token_record = session.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(raw_token))
        .with_for_update()
    )
    if token_record is None:
        raise AuthError("NOT_FOUND", "Refresh token was not found.", 404)
    if token_record.revoked_at is None:
        token_record.revoked_at = datetime.now(UTC)
        session.commit()
