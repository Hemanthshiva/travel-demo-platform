"""Environment-based Auth Service settings."""

from functools import lru_cache
from typing import ClassVar

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Secrets are read only from the environment."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="AUTH_",
        env_file=(".env", "services/auth_service/.env"),
        extra="ignore",
    )

    database_url: str = "sqlite:///./auth_service.db"
    jwt_secret_key: SecretStr = SecretStr("")
    jwt_issuer: str = "travel-app-auth-service"
    jwt_audience: str = "travel-app-api"
    access_token_minutes: int = Field(default=15, gt=0)
    refresh_token_days: int = Field(default=7, gt=0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings loaded from AUTH_-prefixed environment variables."""
    return Settings()
