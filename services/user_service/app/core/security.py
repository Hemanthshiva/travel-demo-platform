"""Local cryptographic validation for Auth-issued access tokens."""

from uuid import UUID

import jwt

from .config import Settings


def decode_user_access_token(token: str, settings: Settings) -> UUID:
    """Validate access-token signature, issuer, audience, claims, and subject."""
    secret = settings.auth_jwt_secret_key.get_secret_value()
    if len(secret) < 32:
        raise jwt.InvalidTokenError("Signing key is not configured")
    claims = jwt.decode(
        token,
        secret,
        algorithms=["HS256"],
        issuer=settings.auth_jwt_issuer,
        audience=settings.auth_jwt_audience,
        options={"require": ["sub", "exp", "iat", "iss", "aud", "type", "jti", "sid"]},
    )
    if claims.get("type") != "access" or not isinstance(claims.get("role"), str):
        raise jwt.InvalidTokenError("Invalid access token claims")
    subject = claims.get("sub")
    session_id = claims.get("sid")
    if not isinstance(subject, str) or not isinstance(session_id, str):
        raise jwt.InvalidTokenError("Invalid access token identity")
    UUID(session_id)
    return UUID(subject)
