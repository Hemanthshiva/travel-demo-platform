"""Validated Auth Service API schemas."""

from datetime import datetime
from typing import Annotated, ClassVar
from uuid import UUID

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


def _normalize_email(value: str) -> str:
    try:
        result = validate_email(
            value.strip(), check_deliverability=False, test_environment=True
        )
    except EmailNotValidError as exc:
        raise ValueError("Invalid email address") from exc
    return result.normalized.lower()


EmailAddress = Annotated[str, AfterValidator(_normalize_email)]


class RegisterRequest(BaseModel):
    """Public customer registration request."""

    email: EmailAddress
    password: str = Field(min_length=12, max_length=128)
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)

    @field_validator("first_name", "last_name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class LoginRequest(BaseModel):
    """Credential login request."""

    email: EmailAddress
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    """Refresh-token rotation request."""

    refresh_token: str = Field(min_length=32, max_length=256)


class LogoutRequest(BaseModel):
    """Authenticated logout request."""

    refresh_token: str = Field(min_length=32, max_length=256)


class UserResponse(BaseModel):
    """Safe user projection; sensitive fields are intentionally absent."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailAddress
    first_name: str
    last_name: str
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    """Issued access and refresh tokens with their associated user."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserResponse


class TokenValidationResponse(BaseModel):
    """Minimal user identity returned by the internal token validation API."""

    user_id: UUID


class LogoutResponse(BaseModel):
    """Successful logout result."""

    status: str = "logged_out"
