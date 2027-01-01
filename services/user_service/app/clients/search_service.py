"""Typed HTTP client for the Search Service."""

import httpx
from pydantic import ValidationError

from ..db.models import SearchType
from ..schemas.search_results import (
    CombinedSearchResults,
    SearchPageResults,
    SearchResults,
)


class SearchServiceUnavailable(Exception):
    """Raised when the Search Service cannot be reached."""


class SearchServiceResponseError(Exception):
    """Raised when Search returns an error or an invalid response shape."""


class SearchServiceClient:
    """Forward saved criteria and validate Search responses before returning them."""

    _ENDPOINTS = {
        SearchType.FLIGHT: "flights",
        SearchType.HOTEL: "hotels",
        SearchType.HOLIDAY: "holidays",
        SearchType.COMBINED: "combined",
    }

    def __init__(self, base_url: str, http_client: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._http_client = http_client

    async def check_ready(self) -> bool:
        """Return whether Search's readiness endpoint is responding."""
        try:
            response = await self._http_client.get(f"{self._base_url}/health/ready")
        except httpx.RequestError:
            return False
        return response.status_code == 200

    async def run_search(
        self,
        search_type: SearchType,
        search_parameters: dict[str, object],
        correlation_id: str,
    ) -> SearchResults:
        """Execute normalized criteria and validate the matching result envelope."""
        query_parameters = _query_parameters(search_parameters)
        endpoint = self._ENDPOINTS[search_type]
        try:
            response = await self._http_client.get(
                f"{self._base_url}/api/v1/search/{endpoint}",
                params=query_parameters,
                headers={"X-Correlation-ID": correlation_id},
            )
        except httpx.RequestError:
            raise SearchServiceUnavailable from None
        if response.status_code != 200:
            raise SearchServiceResponseError
        try:
            if search_type is SearchType.COMBINED:
                return CombinedSearchResults.model_validate(response.json())
            return SearchPageResults.model_validate(response.json())
        except ValidationError, ValueError, TypeError:
            raise SearchServiceResponseError from None


QueryParamValue = str | int | float | bool | None


def _query_parameters(
    parameters: dict[str, object],
) -> list[tuple[str, QueryParamValue]]:
    """Convert JSON values into HTTP query parameters without logging criteria."""
    pairs: list[tuple[str, QueryParamValue]] = []
    for key, value in parameters.items():
        if value is None:
            continue
        if isinstance(value, list):
            pairs.extend((key, str(item)) for item in value)
        elif isinstance(value, bool):
            pairs.append((key, str(value).lower()))
        else:
            pairs.append((key, str(value)))
    return pairs
