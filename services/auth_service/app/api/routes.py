"""Authentication API routes."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError

from services.auth_service.app.api.dependencies import (
    SessionDependency,
    get_current_user,
)
from services.auth_service.app.core.auth import (
    AuthError,
    login_user,
    register_user,
    revoke_refresh_token,
    rotate_refresh_token,
)
from services.auth_service.app.core.config import get_settings
from services.auth_service.app.db.models import User
from services.auth_service.app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    LogoutResponse,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    TokenValidationResponse,
    UserResponse,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
CurrentUser = Annotated[User, Depends(get_current_user)]


def _token_response(user: User, access_token: str, refresh_token: str) -> TokenResponse:
    settings = get_settings()
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.access_token_minutes * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=201)
def register(request: RegisterRequest, session: SessionDependency) -> TokenResponse:
    """Register a customer and return an access/refresh token pair."""
    try:
        user, access_token, refresh_token = register_user(
            request, session, get_settings()
        )
    except AuthError:
        raise
    except IntegrityError:
        session.rollback()
        raise AuthError(
            "CONFLICT", "An account with this email already exists.", 409
        ) from None
    return _token_response(user, access_token, refresh_token)


@router.post("/login", response_model=TokenResponse)
def login(request: LoginRequest, session: SessionDependency) -> TokenResponse:
    """Authenticate an existing active user."""
    user, access_token, refresh_token = login_user(
        str(request.email), request.password, session, get_settings()
    )
    return _token_response(user, access_token, refresh_token)


@router.post("/refresh", response_model=TokenResponse)
def refresh(request: RefreshRequest, session: SessionDependency) -> TokenResponse:
    """Rotate a refresh token and return a new token pair."""
    user, access_token, refresh_token = rotate_refresh_token(
        request.refresh_token, session, get_settings()
    )
    return _token_response(user, access_token, refresh_token)


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: LogoutRequest,
    session: SessionDependency,
) -> LogoutResponse:
    """Revoke the session represented by the supplied opaque refresh token."""
    revoke_refresh_token(request.refresh_token, session)
    return LogoutResponse()


@router.get("/token/introspect", response_model=TokenValidationResponse)
def introspect_token(current_user: CurrentUser) -> TokenValidationResponse:
    """Validate an active access token without exposing user profile details."""
    return TokenValidationResponse(user_id=current_user.id)


@router.get("/me", response_model=UserResponse)
def me(current_user: CurrentUser) -> UserResponse:
    """Return the current authenticated user's safe profile."""
    return UserResponse.model_validate(current_user)
