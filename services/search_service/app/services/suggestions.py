"""Destination and airport autocomplete backed by Catalog airport records."""

from __future__ import annotations

from typing import cast

from ..clients.catalog import CatalogReader
from ..core.errors import CatalogUnavailable
from ..schemas.search import Suggestion, SuggestionsParams, SuggestionsResponse


class SuggestionsService:
    """Build stable airport and city suggestions from Catalog airports."""

    def __init__(self, catalog: CatalogReader) -> None:
        self._catalog = catalog

    async def search(
        self, params: SuggestionsParams, correlation_id: str
    ) -> SuggestionsResponse:
        payload = await self._catalog.get_json(
            "/api/v1/airports",
            {"query": params.q, "page": 1, "page_size": 100},
            correlation_id,
        )
        raw_items = payload.get("items", [])
        if not isinstance(raw_items, list):
            raise CatalogUnavailable("The catalog returned invalid suggestions.")

        suggestions: list[Suggestion] = []
        destinations: dict[str, tuple[str, str]] = {}
        for raw in raw_items:
            if not isinstance(raw, dict):
                continue
            airport = cast(dict[str, object], raw)
            code = _string_value(airport, "code")
            name = _string_value(airport, "name")
            city = _string_value(airport, "city")
            country = _string_value(airport, "country")
            if not all((code, name, city, country)):
                continue
            suggestions.append(
                Suggestion(
                    type="airport",
                    value=code,
                    label=f"{name} ({code})",
                    code=code,
                    city=city,
                    country=country,
                )
            )
            destinations.setdefault(city.casefold(), (city, country))

        for city, country in sorted(
            destinations.values(), key=lambda value: (value[0].casefold(), value[1])
        ):
            suggestions.append(
                Suggestion(
                    type="destination",
                    value=city,
                    label=f"{city}, {country}",
                    city=city,
                    country=country,
                )
            )
        suggestions.sort(key=lambda item: (item.type, item.label.casefold()))
        return SuggestionsResponse(items=suggestions[: params.limit])


def _string_value(payload: dict[str, object], key: str) -> str:
    value = payload.get(key)
    return value.strip() if isinstance(value, str) else ""
