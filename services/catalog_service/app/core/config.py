"""Environment-based Catalog Service settings."""

from pathlib import Path
from typing import ClassVar

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """Runtime configuration; credentials are read only from the environment."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="CATALOG_",
        env_file=_PROJECT_ROOT / ".env",
        extra="ignore",
    )

    database_url: str = "sqlite:///./catalog_service.db"
    redis_url: str = "redis://localhost:6379/1"
    booking_service_token: SecretStr = Field(
        default=SecretStr(""), validation_alias="CATALOG_BOOKING_SERVICE_TOKEN"
    )
    log_level: str = Field(default="INFO", min_length=1, max_length=20)


settings = Settings()
