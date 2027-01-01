"""Environment-based User Service settings."""

from functools import lru_cache
from pathlib import Path
from typing import ClassVar

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[4]
_SERVICE_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime database, JWT verification, and Search Service configuration."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="USER_",
        env_file=(_SERVICE_ROOT / ".env", _PROJECT_ROOT / ".env"),
        extra="ignore",
    )

    database_url: str = "sqlite:///./user_service.db"
    auth_jwt_secret_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="AUTH_JWT_SECRET_KEY"
    )
    auth_jwt_issuer: str = Field(
        default="travel-app-auth-service", validation_alias="AUTH_JWT_ISSUER"
    )
    auth_jwt_audience: str = Field(
        default="travel-app-api", validation_alias="AUTH_JWT_AUDIENCE"
    )
    auth_base_url: str = Field(default="http://auth-service:8000", min_length=1)
    search_base_url: str = Field(default="http://search-service:8000", min_length=1)
    log_level: str = Field(default="INFO", min_length=1, max_length=20)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings loaded from environment variables."""
    return Settings()
