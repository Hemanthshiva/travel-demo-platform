"""Environment-based Search Service settings."""

from pathlib import Path
from typing import ClassVar

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PROJECT_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    """Runtime configuration for Catalog, Redis, and cache lifetimes."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix="SEARCH_",
        env_file=_PROJECT_ROOT / ".env",
        extra="ignore",
    )

    catalog_base_url: str = "http://catalog-service:8000"
    redis_url: str = "redis://redis:6379/1"
    catalog_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    flight_hotel_cache_ttl_seconds: int = Field(default=300, ge=1, le=3600)
    holiday_cache_ttl_seconds: int = Field(default=900, ge=1, le=86400)
    groq_fallback_enabled: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "GROQ_FALLBACK_ENABLED",
            "SEARCH_GROQ_ENABLED",
            "SEARCH_GROQ_FALLBACK_ENABLED",
        ),
    )
    groq_api_key: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        validation_alias=AliasChoices("GROQ_API_KEY", "SEARCH_GROQ_API_KEY"),
    )
    groq_model: str = Field(
        default="openai/gpt-oss-20b",
        min_length=1,
        max_length=100,
        validation_alias=AliasChoices("GROQ_MODEL", "SEARCH_GROQ_MODEL"),
    )
    groq_min_results_before_fallback: int = Field(
        default=4,
        ge=1,
        le=5,
        validation_alias=AliasChoices("GROQ_MIN_RESULTS_BEFORE_FALLBACK"),
    )
    groq_cache_ttl_hours: int = Field(
        default=24,
        ge=1,
        le=168,
        validation_alias=AliasChoices("GROQ_CACHE_TTL_HOURS"),
    )
    log_level: str = Field(default="INFO", min_length=1, max_length=20)

    @field_validator("groq_api_key", mode="before")
    @classmethod
    def normalize_empty_groq_api_key(cls, value: object) -> object:
        """Treat a blank optional Compose secret as unset."""
        if isinstance(value, str) and not value.strip():
            return None
        return value


settings = Settings()
