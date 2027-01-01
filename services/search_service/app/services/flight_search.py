"""Catalog-first flight search with cached AI demo flights."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import cast
from uuid import uuid4

from pydantic import ValidationError

from ..clients.catalog import CatalogReader
from ..clients.groq_client import FlightRecommender
from ..core.cache import (
    JSONCache,
    make_cache_key,
    read_cached_model,
    write_cached_model,
)
from ..core.errors import CatalogInvalidResponse, CatalogRejected, CatalogUnavailable
from ..schemas.search import (
    AirportSummary,
    FlightRecommendationSet,
    FlightResult,
    FlightSearchParams,
    PageResponse,
)

logger = logging.getLogger(__name__)


class FlightSearchService:
    """Prefer Catalog inventory and fill empty first pages with cached AI ideas."""

    def __init__(
        self,
        catalog: CatalogReader,
        cache: JSONCache,
        ttl_seconds: int,
        recommender: FlightRecommender | None = None,
        *,
        ai_enabled: bool = False,
        ai_cache_ttl_seconds: int = 86_400,
        max_results_before_fallback: int = 4,
    ) -> None:
        self._catalog = catalog
        self._cache = cache
        self._ttl_seconds = ttl_seconds
        self._recommender = recommender
        self._ai_enabled = ai_enabled
        self._ai_cache_ttl_seconds = ai_cache_ttl_seconds
        self._max_results_before_fallback = max_results_before_fallback

    async def search(
        self, params: FlightSearchParams, correlation_id: str, nocache: bool = False
    ) -> PageResponse[FlightResult]:
        """Return Catalog flights, or bookable fictional AI demos when empty."""
        cache_key = make_cache_key(
            "flights:v3", cast(dict[str, object], params.model_dump(mode="json"))
        )
        page: PageResponse[FlightResult] | None = None
        if not nocache:
            cached = await read_cached_model(
                self._cache, cache_key, PageResponse[FlightResult]
            )
            if cached is not None:
                if cached.total > 0 or not self._can_generate(params):
                    return cached
                page = cached

        if page is None:
            payload = await self._catalog.get_json(
                "/api/v1/flights/search",
                cast(
                    dict[str, object], params.model_dump(mode="json", exclude_none=True)
                ),
                correlation_id,
            )
            page = PageResponse[FlightResult].model_validate(payload)

        if page.total == 0 and params.page == 1 and self._can_generate(params):
            ai_page = await self._ai_fallback(params, correlation_id, nocache)
            if ai_page is not None:
                if not nocache:
                    await write_cached_model(
                        self._cache, cache_key, ai_page, self._ttl_seconds
                    )
                return ai_page

        if not nocache:
            await write_cached_model(self._cache, cache_key, page, self._ttl_seconds)
        return page

    def _can_generate(self, params: FlightSearchParams) -> bool:
        return (
            self._ai_enabled
            and self._recommender is not None
            and params.page == 1
            and params.airline is None
        )

    async def _ai_fallback(
        self, params: FlightSearchParams, correlation_id: str, nocache: bool
    ) -> PageResponse[FlightResult] | None:
        cache_key = self._recommendation_cache_key(params)
        recommendations: FlightRecommendationSet | None = None
        if not nocache:
            recommendations = await read_cached_model(
                self._cache, cache_key, FlightRecommendationSet
            )

        if recommendations is None:
            preferences = params.model_dump(
                mode="json",
                exclude_none=True,
                exclude={"page", "page_size", "sort"},
            )
            prompt = json.dumps(
                {
                    "preferences": preferences,
                    "suggestion_count": self._max_results_before_fallback,
                    "currency": "GBP",
                    "traveller_origin_context": "United Kingdom",
                },
                separators=(",", ":"),
            )
            try:
                if self._recommender is None:
                    return None
                recommendations = await self._recommender.generate_flights(prompt)
            except Exception as exc:
                logger.warning(
                    "Groq flight fallback failed (%s, status=%s); "
                    "returning Catalog results",
                    type(exc).__name__,
                    getattr(exc, "status_code", None),
                )
                return None
            if not nocache:
                await write_cached_model(
                    self._cache,
                    cache_key,
                    recommendations,
                    self._ai_cache_ttl_seconds,
                )

        origin, destination = await asyncio.gather(
            self._airport_summary(params.origin, correlation_id),
            self._airport_summary(params.destination, correlation_id),
        )
        items: list[FlightResult] = []
        for index, suggestion in enumerate(recommendations.recommendations, start=1):
            if params.max_stops is not None and suggestion.stops > params.max_stops:
                continue
            estimate = Decimal(suggestion.estimated_price_gbp)
            if params.min_price is not None and estimate < params.min_price:
                continue
            if params.max_price is not None and estimate > params.max_price:
                continue
            departure = datetime.combine(
                params.departure_date,
                time(hour=suggestion.departure_hour_utc),
                tzinfo=UTC,
            )
            ai_id = f"ai_{uuid4().hex}"
            arrival = departure + timedelta(minutes=suggestion.duration_minutes)
            flight_number = f"DEMO-{index:02d}"
            snapshot = {
                "type": "FLIGHT",
                "id": ai_id,
                "flight_number": flight_number,
                "airline_code": "AI",
                "airline_name": "Fictional Demo Air",
                "origin": origin.model_dump(mode="json"),
                "destination": destination.model_dump(mode="json"),
                "departure_time": departure.isoformat(),
                "arrival_time": arrival.isoformat(),
                "duration_minutes": suggestion.duration_minutes,
                "stops": suggestion.stops,
                "cabin_class": params.cabin_class or "ECONOMY",
                "price": str(estimate),
                "currency": "GBP",
                "is_demo": True,
            }
            items.append(
                FlightResult(
                    source_item_id=ai_id,
                    source="ai_generated",
                    is_bookable=True,
                    flight_number=flight_number,
                    airline_code="AI",
                    airline_name="Fictional Demo Air",
                    origin=origin,
                    destination=destination,
                    departure_time=departure,
                    arrival_time=arrival,
                    duration_minutes=suggestion.duration_minutes,
                    stops=suggestion.stops,
                    cabin_class=params.cabin_class or "ECONOMY",
                    available_seats=0,
                    price=estimate,
                    currency="GBP",
                    is_ai_generated=True,
                    indicative_price=False,
                    item_snapshot=snapshot,
                )
            )
            if len(items) >= min(
                self._max_results_before_fallback, params.page_size
            ):
                break

        items.sort(
            key={
                "price": lambda item: (item.price, item.departure_time),
                "duration": lambda item: (item.duration_minutes, item.departure_time),
                "departure": lambda item: (item.departure_time, item.price),
            }[params.sort]
        )
        total = len(items)
        return PageResponse(
            items=items,
            page=params.page,
            page_size=params.page_size,
            total=total,
            pages=(total + params.page_size - 1) // params.page_size,
        )

    async def _airport_summary(
        self, code: str, correlation_id: str
    ) -> AirportSummary:
        try:
            payload = await self._catalog.get_json(
                f"/api/v1/airports/{code}", None, correlation_id
            )
            return AirportSummary.model_validate(payload)
        except (
            CatalogInvalidResponse,
            CatalogRejected,
            CatalogUnavailable,
            ValidationError,
        ):
            return AirportSummary(
                code=code,
                name=code,
                city=code,
                country="Unknown",
                timezone="UTC",
            )

    @staticmethod
    def _recommendation_cache_key(params: FlightSearchParams) -> str:
        criteria = params.model_dump(
            mode="json",
            exclude_none=True,
            exclude={"page", "page_size", "sort"},
        )
        canonical = json.dumps(criteria, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
        return f"groq:flights:{digest}"
