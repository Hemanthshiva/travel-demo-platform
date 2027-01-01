"""Catalog-first holiday search with cached Groq fill-in ideas."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Literal, cast
from urllib.parse import quote

from pydantic import ValidationError

from ..clients.catalog import CatalogReader
from ..clients.groq_client import HolidayRecommender
from ..core.cache import (
    JSONCache,
    read_cached_model,
    write_cached_model,
)
from ..core.errors import (
    CatalogInvalidResponse,
    CatalogRejected,
    CatalogUnavailable,
)
from ..schemas.search import (
    HolidayPackageResult,
    HolidayPackageResultSet,
    HolidaySearchParams,
    HolidaySearchResponse,
    PageResponse,
)

logger = logging.getLogger(__name__)


class HolidaySearchService:
    """Prefer current Catalog inventory and use Groq only to fill a short page."""

    def __init__(
        self,
        catalog: CatalogReader,
        cache: JSONCache,
        ttl_seconds: int,
        groq: HolidayRecommender | None = None,
        *,
        groq_enabled: bool = False,
        groq_cache_ttl_seconds: int | None = None,
        min_results_before_fallback: int = 4,
    ) -> None:
        self._catalog = catalog
        self._cache = cache
        self._groq = groq
        self._groq_enabled = groq_enabled
        self._groq_cache_ttl_seconds = groq_cache_ttl_seconds or ttl_seconds
        self._min_results_before_fallback = min_results_before_fallback

    async def search(
        self,
        params: HolidaySearchParams,
        correlation_id: str,
        groq_refresh: bool = False,
    ) -> HolidaySearchResponse:
        """Search Catalog on every request and fill short first pages with cached AI."""
        values = params.model_dump(mode="json", exclude_none=True)
        values["min_rating"] = values.pop("rating_min", None)

        try:
            payload = await self._catalog.get_json(
                "/api/v1/holidays/search",
                cast(dict[str, object], values),
                correlation_id,
            )
            try:
                page = PageResponse[HolidayPackageResult].model_validate(payload)
            except ValidationError as exc:
                raise CatalogInvalidResponse() from exc
        except CatalogRejected, CatalogInvalidResponse:
            raise
        except CatalogUnavailable:
            page = PageResponse[HolidayPackageResult](
                items=[],
                page=params.page,
                page_size=params.page_size,
                total=0,
                pages=0,
            )
            catalog_unavailable = True
        else:
            catalog_unavailable = False

        broad_search = params.destination is None and params.page == 1
        if (
            page.total >= self._min_results_before_fallback
            and not broad_search
        ):
            return self._response(page, source="catalog")
        if params.page != 1 or not self._groq_enabled or self._groq is None:
            if catalog_unavailable:
                raise CatalogUnavailable()
            return self._response(page, source="catalog")

        if broad_search:
            fill_count = self._min_results_before_fallback
        else:
            page_target = min(self._min_results_before_fallback, params.page_size)
            fill_count = max(0, page_target - len(page.items))
        if fill_count == 0:
            if catalog_unavailable:
                raise CatalogUnavailable()
            return self._response(page, source="catalog")

        try:
            recommendations = await self._recommendations(params, groq_refresh)
        except Exception as exc:
            status_code = getattr(exc, "status_code", None)
            logger.warning(
                "Groq holiday fallback failed (%s, status=%s); "
                "returning Catalog results",
                type(exc).__name__,
                status_code,
            )
            if catalog_unavailable:
                raise CatalogUnavailable() from None
            return self._response(page, source="catalog")

        ai_items = self._fill_with_recommendations(
            page.items, recommendations, params, fill_count
        )
        if catalog_unavailable and not ai_items:
            raise CatalogUnavailable()

        combined_items = [*page.items, *ai_items]
        combined_total = page.total + len(ai_items)
        source: Literal["catalog", "groq", "mixed"] = (
            "mixed" if page.items and ai_items else "groq" if ai_items else "catalog"
        )
        return HolidaySearchResponse(
            items=combined_items,
            page=page.page,
            page_size=page.page_size,
            total=combined_total,
            pages=(combined_total + page.page_size - 1) // page.page_size,
            source=source,
        )

    async def _recommendations(
        self, params: HolidaySearchParams, groq_refresh: bool
    ) -> list[HolidayPackageResult]:
        """Read the criteria cache or generate and cache bounded demo packages."""
        cache_key = self._cache_key(params)
        if not groq_refresh:
            cached = await read_cached_model(
                self._cache, cache_key, HolidayPackageResultSet
            )
            if cached is not None:
                return cached.packages

        cache_params = params.model_dump(
            mode="json",
            exclude_none=True,
            exclude={"page", "page_size", "sort"},
        )
        prompt = json.dumps(
            {
                "preferences": cache_params,
                "suggestion_count": self._min_results_before_fallback,
                "currency": "GBP",
                "traveller_origin_context": "United Kingdom",
            },
            separators=(",", ":"),
        )
        result = await self._groq.generate(prompt) if self._groq is not None else None
        if result is None:
            return []
        await write_cached_model(
            self._cache, cache_key, result, self._groq_cache_ttl_seconds
        )
        return result.packages

    def _cache_key(self, params: HolidaySearchParams) -> str:
        """Keep the readable destination/month/traveller key and hash full criteria."""
        destination = re.sub(r"[^a-z0-9]+", "-", (params.destination or "any").lower())
        destination = destination.strip("-") or "any"
        month = params.start_date.strftime("%Y-%m") if params.start_date else "any"
        travellers = params.travellers
        criteria = params.model_dump(
            mode="json",
            exclude_none=True,
            exclude={"page", "page_size", "sort"},
        )
        canonical = json.dumps(criteria, sort_keys=True, separators=(",", ":"))
        criteria_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
        return (
            f"groq:holidays:v2:{quote(destination, safe='-')}:{month}:"
            f"{travellers}:{criteria_hash}"
        )

    @staticmethod
    def _fill_with_recommendations(
        catalog_items: list[HolidayPackageResult],
        recommendations: list[HolidayPackageResult],
        params: HolidaySearchParams,
        fill_count: int,
    ) -> list[HolidayPackageResult]:
        """Select valid demo packages and avoid duplicates with Catalog results."""
        existing_names = {
            (item.name.casefold(), item.destination.casefold())
            for item in catalog_items
        }
        ai_items: list[HolidayPackageResult] = []
        for suggestion in recommendations:
            key = (suggestion.name.casefold(), suggestion.destination.casefold())
            estimate = suggestion.price
            if key in existing_names:
                continue
            if params.min_price is not None and estimate < params.min_price:
                continue
            if params.max_price is not None and estimate > params.max_price:
                continue
            ai_items.append(suggestion)
            existing_names.add(key)
            if len(ai_items) >= fill_count:
                break
        return ai_items

    @staticmethod
    def _response(
        page: PageResponse[HolidayPackageResult],
        *,
        source: Literal["catalog", "groq", "mixed"],
    ) -> HolidaySearchResponse:
        return HolidaySearchResponse(
            items=page.items,
            page=page.page,
            page_size=page.page_size,
            total=page.total,
            pages=page.pages,
            source=source,
        )
