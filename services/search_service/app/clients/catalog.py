"""HTTP client for the read-only Catalog Service API."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Protocol, cast

import httpx

from ..core.errors import CatalogInvalidResponse, CatalogRejected, CatalogUnavailable

MAX_DISTANCE_SORT_RESULTS = 5_000
CATALOG_PAGE_SIZE = 100


class CatalogReader(Protocol):
    """Operations Search requires from its Catalog dependency."""

    async def get_json(
        self,
        path: str,
        params: Mapping[str, object] | None,
        correlation_id: str,
    ) -> dict[str, object]: ...

    async def get_all_pages(
        self,
        path: str,
        params: Mapping[str, object],
        correlation_id: str,
    ) -> tuple[list[dict[str, object]], int]: ...

    async def check_ready(self, correlation_id: str) -> bool: ...


class CatalogClient:
    """Call Catalog with a ten-second-configured client and one connect retry."""

    def __init__(self, base_url: str, client: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = client

    async def get_json(
        self,
        path: str,
        params: Mapping[str, object] | None,
        correlation_id: str,
    ) -> dict[str, object]:
        """GET a Catalog JSON object, retrying connection failures once."""
        headers = {"X-Correlation-ID": correlation_id}
        url = f"{self._base_url}/{path.lstrip('/')}"
        query_params = httpx.QueryParams(_string_query_params(params or {}))
        for attempt in range(2):
            try:
                response = await self._client.get(
                    url, params=query_params, headers=headers
                )
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                if attempt == 0:
                    continue
                raise CatalogUnavailable() from exc
            except httpx.RequestError as exc:
                raise CatalogUnavailable() from exc
            if response.status_code >= 500:
                raise CatalogUnavailable()
            if response.status_code >= 400:
                raise CatalogRejected()
            try:
                payload = response.json()
            except ValueError as exc:
                raise CatalogInvalidResponse() from exc
            if not isinstance(payload, dict):
                raise CatalogInvalidResponse()
            return cast(dict[str, object], payload)
        raise CatalogUnavailable()

    async def get_all_pages(
        self,
        path: str,
        params: Mapping[str, object],
        correlation_id: str,
    ) -> tuple[list[dict[str, object]], int]:
        """Read all Catalog pages for Search-owned global distance sorting."""
        first_params = dict(params)
        first_params.update(page=1, page_size=CATALOG_PAGE_SIZE)
        first_page = await self.get_json(path, first_params, correlation_id)
        total = _read_nonnegative_int(first_page, "total")
        pages = _read_nonnegative_int(first_page, "pages")
        if total > MAX_DISTANCE_SORT_RESULTS:
            raise CatalogUnavailable(
                "Too many catalog results to sort by distance safely."
            )
        first_items = _read_items(first_page)
        if pages <= 1:
            return first_items, total
        if pages != math.ceil(total / CATALOG_PAGE_SIZE):
            raise CatalogUnavailable("The catalog returned inconsistent pagination.")

        items = list(first_items)
        for page_number in range(2, pages + 1):
            page_params = dict(first_params)
            page_params["page"] = page_number
            payload = await self.get_json(path, page_params, correlation_id)
            items.extend(_read_items(payload))
        return items, total

    async def check_ready(self, correlation_id: str) -> bool:
        """Return whether Catalog's PostgreSQL-backed readiness endpoint is up."""
        try:
            await self.get_json("/health/ready", None, correlation_id)
        except CatalogUnavailable:
            return False
        return True


def _string_query_params(
    params: Mapping[str, object],
) -> dict[str, str | list[str]]:
    """Flatten repeated query values into HTTPX-compatible query parameters."""
    query_params: dict[str, str | list[str]] = {}
    for name, value in params.items():
        if value is None:
            continue
        values = value if isinstance(value, list | tuple) else [value]
        strings = [str(item) for item in values if item is not None]
        if strings:
            query_params[name] = strings if len(strings) > 1 else strings[0]
    return query_params


def _read_items(payload: Mapping[str, object]) -> list[dict[str, object]]:
    value = payload.get("items")
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise CatalogUnavailable("The catalog returned an invalid result page.")
    return cast(list[dict[str, object]], value)


def _read_nonnegative_int(payload: Mapping[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CatalogUnavailable("The catalog returned invalid pagination metadata.")
    return value
