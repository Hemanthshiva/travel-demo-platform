"""FastAPI factories for request-scoped Search orchestrators."""

from typing import Protocol, cast

from fastapi import Request

from ..clients.catalog import CatalogReader
from ..clients.groq_client import SearchRecommender
from ..core.cache import JSONCache
from ..core.config import settings
from ..services.combined_orchestrator import CombinedSearchOrchestrator
from ..services.flight_search import FlightSearchService
from ..services.holiday_search import HolidaySearchService
from ..services.hotel_search import HotelSearchService
from ..services.suggestions import SuggestionsService


class SearchState(Protocol):
    catalog_client: CatalogReader
    search_cache: JSONCache
    groq_client: SearchRecommender | None


class SearchApplication(Protocol):
    state: SearchState


def _runtime(request: Request) -> tuple[CatalogReader, JSONCache]:
    state = cast(SearchApplication, cast(object, request.app)).state
    return state.catalog_client, state.search_cache


def get_flight_search(request: Request) -> FlightSearchService:
    state = cast(SearchApplication, cast(object, request.app)).state
    return FlightSearchService(
        state.catalog_client,
        state.search_cache,
        settings.flight_hotel_cache_ttl_seconds,
        state.groq_client,
        ai_enabled=(settings.groq_fallback_enabled and bool(settings.groq_api_key)),
        ai_cache_ttl_seconds=settings.groq_cache_ttl_hours * 3600,
        max_results_before_fallback=settings.groq_min_results_before_fallback,
    )


def get_hotel_search(request: Request) -> HotelSearchService:
    state = cast(SearchApplication, cast(object, request.app)).state
    return HotelSearchService(
        state.catalog_client,
        state.search_cache,
        settings.flight_hotel_cache_ttl_seconds,
        state.groq_client,
        ai_enabled=(settings.groq_fallback_enabled and bool(settings.groq_api_key)),
        ai_cache_ttl_seconds=settings.groq_cache_ttl_hours * 3600,
        max_results_before_fallback=settings.groq_min_results_before_fallback,
    )


def get_holiday_search(request: Request) -> HolidaySearchService:
    state = cast(SearchApplication, cast(object, request.app)).state
    return HolidaySearchService(
        state.catalog_client,
        state.search_cache,
        settings.holiday_cache_ttl_seconds,
        state.groq_client,
        groq_enabled=(settings.groq_fallback_enabled and bool(settings.groq_api_key)),
        groq_cache_ttl_seconds=settings.groq_cache_ttl_hours * 3600,
        min_results_before_fallback=settings.groq_min_results_before_fallback,
    )


def get_combined_search(request: Request) -> CombinedSearchOrchestrator:
    state = cast(SearchApplication, cast(object, request.app)).state
    return CombinedSearchOrchestrator(
        state.catalog_client,
        state.search_cache,
        settings.flight_hotel_cache_ttl_seconds,
        settings.flight_hotel_cache_ttl_seconds,
        state.groq_client,
        ai_enabled=(settings.groq_fallback_enabled and bool(settings.groq_api_key)),
        ai_cache_ttl_seconds=settings.groq_cache_ttl_hours * 3600,
        max_results_before_fallback=settings.groq_min_results_before_fallback,
    )


def get_suggestions(request: Request) -> SuggestionsService:
    catalog, _cache = _runtime(request)
    return SuggestionsService(catalog)
