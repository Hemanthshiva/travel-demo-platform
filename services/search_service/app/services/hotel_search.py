"""Catalog-first hotel search with cached AI demo stays."""

from __future__ import annotations

import hashlib
import json
import logging
import math
from decimal import Decimal
from typing import cast
from uuid import uuid4

from ..clients.catalog import CatalogReader
from ..clients.groq_client import HotelRecommender
from ..core.cache import (
    JSONCache,
    make_cache_key,
    read_cached_model,
    write_cached_model,
)
from ..schemas.search import (
    HotelRecommendationSet,
    HotelResult,
    HotelSearchParams,
    PageResponse,
)

logger = logging.getLogger(__name__)


class HotelSearchService:
    """Prefer Catalog inventory and fill empty first pages with cached AI ideas."""

    def __init__(
        self,
        catalog: CatalogReader,
        cache: JSONCache,
        ttl_seconds: int,
        recommender: HotelRecommender | None = None,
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
        self, params: HotelSearchParams, correlation_id: str, nocache: bool = False
    ) -> PageResponse[HotelResult]:
        """Return Catalog hotels or bookable fictional demos when none match."""
        cache_key = make_cache_key(
            "hotels:v4", cast(dict[str, object], params.model_dump(mode="json"))
        )
        result: PageResponse[HotelResult] | None = None
        if not nocache:
            cached = await read_cached_model(
                self._cache, cache_key, PageResponse[HotelResult]
            )
            if cached is not None:
                if cached.total > 0 or not self._can_generate(params):
                    return cached
                result = cached

        if result is None:
            catalog_params = self._catalog_params(params)
            if params.sort == "distance":
                raw_items, total = await self._catalog.get_all_pages(
                    "/api/v1/hotels/search", catalog_params, correlation_id
                )
                items = self.sort_by_distance(raw_items)
                start = (params.page - 1) * params.page_size
                result = _page(
                    items[start : start + params.page_size],
                    total,
                    params.page,
                    params.page_size,
                )
            else:
                catalog_params.update(page=params.page, page_size=params.page_size)
                payload = await self._catalog.get_json(
                    "/api/v1/hotels/search", catalog_params, correlation_id
                )
                result = PageResponse[HotelResult].model_validate(payload)

        if result.total == 0 and params.page == 1 and self._can_generate(params):
            ai_page = await self._ai_fallback(
                params, nocache, self._max_results_before_fallback
            )
            if ai_page is not None:
                if not nocache:
                    await write_cached_model(
                        self._cache, cache_key, ai_page, self._ttl_seconds
                    )
                return ai_page

        if (
            0 < result.total < self._max_results_before_fallback
            and params.page == 1
            and self._can_generate(params)
            and len(result.items)
            < min(self._max_results_before_fallback, params.page_size)
        ):
            fill_count = min(
                self._max_results_before_fallback, params.page_size
            ) - len(result.items)
            ai_page = await self._ai_fallback(params, nocache, fill_count)
            if ai_page is not None:
                existing_names = {item.name.casefold() for item in result.items}
                ai_items = [
                    item
                    for item in ai_page.items
                    if item.name.casefold() not in existing_names
                ][:fill_count]
                items = sorted(
                    [*result.items, *ai_items],
                    key=lambda item: (item.lowest_nightly_price, item.name.casefold()),
                )
                result = PageResponse(
                    items=items,
                    page=result.page,
                    page_size=result.page_size,
                    total=result.total + len(ai_items),
                    pages=(
                        result.total + len(ai_items) + result.page_size - 1
                    ) // result.page_size,
                )

        if not nocache:
            await write_cached_model(self._cache, cache_key, result, self._ttl_seconds)
        return result

    def _can_generate(self, params: HotelSearchParams) -> bool:
        return (
            self._ai_enabled
            and self._recommender is not None
            and params.page == 1
            and params.sort == "price"
            and params.min_star_rating is None
            and params.guest_rating_min is None
            and params.refundable_only is None
            and not params.amenities
        )

    async def _ai_fallback(
        self, params: HotelSearchParams, nocache: bool, limit: int
    ) -> PageResponse[HotelResult] | None:
        cache_key = self._recommendation_cache_key(params)
        recommendations: HotelRecommendationSet | None = None
        if not nocache:
            recommendations = await read_cached_model(
                self._cache, cache_key, HotelRecommendationSet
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
                recommendations = await self._recommender.generate_hotels(prompt)
            except Exception as exc:
                logger.warning(
                    "Groq hotel fallback failed (%s, status=%s); "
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

        items: list[HotelResult] = []
        for suggestion in recommendations.recommendations:
            estimate = Decimal(suggestion.estimated_nightly_price_gbp)
            if params.min_price is not None and estimate < params.min_price:
                continue
            if params.max_price is not None and estimate > params.max_price:
                continue
            ai_id = f"ai_{uuid4().hex}"
            hotel = HotelResult(
                source_item_id=ai_id,
                source="ai_generated",
                is_bookable=True,
                name=suggestion.name,
                city=params.destination,
                country=None,
                address="Fictional demo stay",
                latitude=None,
                longitude=None,
                star_rating=None,
                guest_rating=None,
                description=suggestion.description,
                amenities=suggestion.highlights,
                lowest_nightly_price=estimate,
                currency="GBP",
                is_ai_generated=True,
                indicative_price=False,
            )
            hotel.item_snapshot = {
                "type": "HOTEL",
                "id": ai_id,
                "name": hotel.name,
                "city": hotel.city,
                "country": hotel.country,
                "address": hotel.address,
                "description": hotel.description,
                "amenities": hotel.amenities,
                "lowest_nightly_price": str(hotel.lowest_nightly_price),
                "currency": hotel.currency,
                "check_in": params.check_in.isoformat(),
                "check_out": params.check_out.isoformat(),
                "is_demo": True,
            }
            items.append(hotel)
            if len(items) >= min(limit, params.page_size):
                break

        total = len(items)
        return PageResponse(
            items=items,
            page=params.page,
            page_size=params.page_size,
            total=total,
            pages=(total + params.page_size - 1) // params.page_size,
        )

    @staticmethod
    def _recommendation_cache_key(params: HotelSearchParams) -> str:
        criteria = params.model_dump(
            mode="json",
            exclude_none=True,
            exclude={"page", "page_size", "sort"},
        )
        canonical = json.dumps(criteria, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
        return f"groq:hotels:{digest}"

    @staticmethod
    def _catalog_params(params: HotelSearchParams) -> dict[str, object]:
        values = params.model_dump(mode="json", exclude_none=True)
        values.pop("page", None)
        values.pop("page_size", None)
        values["min_stars"] = values.pop("min_star_rating", None)
        values["min_guest_rating"] = values.pop("guest_rating_min", None)
        refundable_only = values.pop("refundable_only", None)
        if refundable_only is not None:
            values["refundable"] = refundable_only
        amenities = values.pop("amenities", [])
        if amenities:
            values["amenity"] = amenities
        if values["sort"] == "rating":
            values["sort"] = "guest_rating"
        elif values["sort"] == "distance":
            values["sort"] = "price"
        return values

    @staticmethod
    def sort_by_distance(
        raw_items: list[dict[str, object]],
    ) -> list[HotelResult]:
        if not raw_items:
            return []
        results = [HotelResult.model_validate(item) for item in raw_items]
        center_latitude = sum(
            float(cast(Decimal, item.latitude)) for item in results
        ) / len(results)
        center_longitude = sum(
            float(cast(Decimal, item.longitude)) for item in results
        ) / len(results)
        for item in results:
            item.distance_km = _haversine_km(
                center_latitude,
                center_longitude,
                float(cast(Decimal, item.latitude)),
                float(cast(Decimal, item.longitude)),
            )
        return sorted(
            results,
            key=lambda item: (
                cast(float, item.distance_km),
                item.name.casefold(),
                item.city.casefold(),
            ),
        )


def _page(
    items: list[HotelResult], total: int, page: int, page_size: int
) -> PageResponse[HotelResult]:
    pages = math.ceil(total / page_size)
    return PageResponse(
        items=items, page=page, page_size=page_size, total=total, pages=pages
    )


def _haversine_km(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    """Calculate great-circle distance between two catalog hotel coordinates."""
    earth_radius_km = 6_371.0088
    lat_a_rad, lat_b_rad = math.radians(lat_a), math.radians(lat_b)
    delta_lat = math.radians(lat_b - lat_a)
    delta_lon = math.radians(lon_b - lon_a)
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a_rad) * math.cos(lat_b_rad) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * earth_radius_km * math.asin(math.sqrt(haversine))
