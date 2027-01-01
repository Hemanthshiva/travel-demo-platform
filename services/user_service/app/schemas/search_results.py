"""Typed result envelopes returned by Search Service endpoints."""

from typing import Literal

from pydantic import BaseModel, Field


class SearchPageResults(BaseModel):
    """Paginated flight, hotel, or holiday search response."""

    items: list[dict[str, object]]
    page: int
    page_size: int
    total: int
    pages: int
    source: Literal["catalog", "groq", "mixed"] = "catalog"
    recommendations: list[dict[str, object]] = Field(default_factory=list)


class CombinedSearchResults(BaseModel):
    """Combined response containing normalized flight and hotel results."""

    flights: list[dict[str, object]]
    hotels: list[dict[str, object]]
    bundles: list[dict[str, object]]


type SearchResults = SearchPageResults | CombinedSearchResults
