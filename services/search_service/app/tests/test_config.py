"""Search Service environment configuration tests."""

import pytest

from services.search_service.app.core.config import Settings


def test_blank_groq_api_key_is_treated_as_unset() -> None:
    assert Settings(groq_api_key="").groq_api_key is None
    assert Settings(groq_api_key="   ").groq_api_key is None


def test_configured_groq_api_key_is_preserved() -> None:
    assert Settings(groq_api_key="test-api-key").groq_api_key == "test-api-key"


def test_phase_two_groq_environment_names_are_loaded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "test-env-key")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("GROQ_FALLBACK_ENABLED", "true")
    monkeypatch.setenv("GROQ_MIN_RESULTS_BEFORE_FALLBACK", "4")
    monkeypatch.setenv("GROQ_CACHE_TTL_HOURS", "24")

    settings = Settings()

    assert settings.groq_api_key == "test-env-key"
    assert settings.groq_model == "openai/gpt-oss-20b"
    assert settings.groq_fallback_enabled is True
    assert settings.groq_min_results_before_fallback == 4
    assert settings.groq_cache_ttl_hours == 24
