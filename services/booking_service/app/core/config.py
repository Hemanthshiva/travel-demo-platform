"""Runtime settings for Booking Service and its HTTP dependencies."""

from functools import lru_cache
from pathlib import Path
from typing import ClassVar

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_SERVICE_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Environment-backed Booking Service configuration."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="BOOKING_",
        env_file=(_SERVICE_ROOT / ".env", _PROJECT_ROOT / ".env"),
        extra="ignore",
    )

    database_url: str = "sqlite:///./booking_service.db"
    auth_base_url: str = Field(default="http://auth-service:8000", min_length=1)
    catalog_base_url: str = Field(default="http://catalog-service:8000", min_length=1)
    catalog_service_token: SecretStr = Field(
        default=SecretStr(""), validation_alias="BOOKING_CATALOG_SERVICE_TOKEN"
    )
    payment_base_url: str = Field(default="http://payment-service:8000", min_length=1)
    auth_jwt_secret_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="AUTH_JWT_SECRET_KEY"
    )
    auth_jwt_issuer: str = Field(
        default="travel-app-auth-service", validation_alias="AUTH_JWT_ISSUER"
    )
    auth_jwt_audience: str = Field(
        default="travel-app-api", validation_alias="AUTH_JWT_AUDIENCE"
    )
    demo_customer_password: SecretStr = Field(
        default=SecretStr(""), validation_alias="AUTH_DEMO_CUSTOMER_PASSWORD"
    )
    quote_ttl_minutes: int = Field(default=15, ge=1, le=1440)
    dependency_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    log_level: str = Field(default="INFO", min_length=1, max_length=20)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached environment settings."""
    return Settings()
