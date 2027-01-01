"""Validated settings and named target profiles for API test runs."""

from __future__ import annotations

from functools import lru_cache
from typing import ClassVar

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from .schemas import EnvironmentName


class EnvironmentProfile(BaseModel):
    """A configured target; callers select its name, never its URL or token."""

    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True)

    name: EnvironmentName
    base_url: AnyHttpUrl
    bearer_token: SecretStr | None = None

    @property
    def normalized_base_url(self) -> str:
        return str(self.base_url).rstrip("/")


class Settings(BaseSettings):
    """Runtime configuration loaded from environment or a local .env file."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="API_TESTING_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    runner_api_token: SecretStr | None = None
    local_base_url: AnyHttpUrl = Field(
        default="http://localhost:8000", validate_default=True
    )
    local_bearer_token: SecretStr | None = None
    dev_base_url: AnyHttpUrl | None = None
    dev_bearer_token: SecretStr | None = None
    staging_base_url: AnyHttpUrl | None = None
    staging_bearer_token: SecretStr | None = None
    request_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    max_concurrent_runs: int = Field(default=4, ge=1, le=32)
    max_stored_runs: int = Field(default=500, ge=1, le=10_000)

    def environments(self) -> dict[EnvironmentName, EnvironmentProfile]:
        """Return only profiles with a configured base URL."""
        configured: dict[EnvironmentName, EnvironmentProfile] = {
            EnvironmentName.LOCAL: EnvironmentProfile(
                name=EnvironmentName.LOCAL,
                base_url=self.local_base_url,
                bearer_token=self.local_bearer_token,
            )
        }
        for name, base_url, bearer_token in (
            (EnvironmentName.DEV, self.dev_base_url, self.dev_bearer_token),
            (
                EnvironmentName.STAGING,
                self.staging_base_url,
                self.staging_bearer_token,
            ),
        ):
            if base_url is not None:
                configured[name] = EnvironmentProfile(
                    name=name,
                    base_url=base_url,
                    bearer_token=bearer_token,
                )
        return configured


@lru_cache
def get_settings() -> Settings:
    """Cache validated process configuration."""
    return Settings()
