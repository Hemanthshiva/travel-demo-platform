"""Password hashing, JWT issuance, and opaque refresh-token helpers."""

import hashlib
import secrets
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import cast
from uuid import UUID, uuid4

import jwt
from pwdlib import PasswordHash

from services.auth_service.app.core.config import Settings
from services.auth_service.app.db.models import UserRole

_password_hasher = PasswordHash.recommended()


def _signing_key(settings: Settings) -> str:
    secret = settings.jwt_secret_key.get_secret_value()
    if len(secret) < 32:
        raise RuntimeError("AUTH_JWT_SECRET_KEY must contain at least 32 characters")
    return secret


def hash_password(password: str) -> str:
    """Hash a password with the recommended Argon2id parameters."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a submitted password without exposing the stored hash."""
    return _password_hasher.verify(password, password_hash)


def create_access_token(
    user_id: UUID, role: UserRole, session_id: UUID, settings: Settings
) -> str:
    """Create a short-lived signed JWT bound to its revocable refresh session."""
    now = datetime.now(UTC)
    expires_at = now + timedelta(minutes=settings.access_token_minutes)
    payload: dict[str, object] = {
        "sub": str(user_id),
        "role": role.value,
        "jti": str(uuid4()),
        "sid": str(session_id),
        "iat": now,
        "exp": expires_at,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "type": "access",
    }
    encoder = cast(Callable[[dict[str, object], str, str], str], jwt.encode)
    return encoder(payload, _signing_key(settings), "HS256")


def decode_access_token(token: str, settings: Settings) -> dict[str, object]:
    """Validate an access JWT and return its claims."""
    decoder = cast(Callable[..., object], jwt.decode)
    decoded = decoder(
        token,
        _signing_key(settings),
        algorithms=["HS256"],
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        options={"require": ["sub", "exp", "iat", "iss", "aud", "type", "jti", "sid"]},
    )
    if not isinstance(decoded, Mapping):
        raise jwt.InvalidTokenError("Invalid token claims")
    claims = cast(Mapping[str, object], decoded)
    if claims.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type")
    return dict(claims)


def create_refresh_token() -> str:
    """Return a cryptographically random opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """Return a one-way SHA-256 digest suitable for database storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
