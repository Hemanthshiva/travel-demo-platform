"""Versioned Search API endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from ..schemas.search import (
    CombinedSearchParams,
    CombinedSearchResponse,
    FlightResult,
    FlightSearchParams,
    HolidaySearchParams,
    HolidaySearchResponse,
    HotelResult,
    HotelSearchParams,
    PageResponse,
    SuggestionsParams,
    SuggestionsResponse,
)
from ..services.combined_orchestrator import CombinedSearchOrchestrator
from ..services.flight_search import FlightSearchService
from ..services.holiday_search import HolidaySearchService
from ..services.hotel_search import HotelSearchService
from ..services.suggestions import SuggestionsService
from .dependencies import (
    get_combined_search,
    get_flight_search,
    get_holiday_search,
    get_hotel_search,
    get_suggestions,
)

router = APIRouter(prefix="/api/v1/search", tags=["search"])


@router.get("/flights", response_model=PageResponse[FlightResult])
async def search_flights(
    params: Annotated[FlightSearchParams, Depends()],
    request: Request,
    service: Annotated[FlightSearchService, Depends(get_flight_search)],
    nocache: bool = Query(default=False),
) -> PageResponse[FlightResult]:
    """Search and paginate flights through the Catalog Service."""
    return await service.search(params, request.state.correlation_id, nocache)


@router.get("/hotels", response_model=PageResponse[HotelResult])
async def search_hotels(
    params: Annotated[HotelSearchParams, Depends()],
    request: Request,
    service: Annotated[HotelSearchService, Depends(get_hotel_search)],
    nocache: bool = Query(default=False),
) -> PageResponse[HotelResult]:
    """Search hotels with amenity, rating, price, and refund filters."""
    return await service.search(params, request.state.correlation_id, nocache)


@router.get("/holidays", response_model=HolidaySearchResponse)
async def search_holidays(
    params: Annotated[HolidaySearchParams, Depends()],
    request: Request,
    service: Annotated[HolidaySearchService, Depends(get_holiday_search)],
    groq_refresh: bool = Query(default=False),
    nocache: bool = Query(default=False),
) -> HolidaySearchResponse:
    """Search Catalog first and optionally refresh AI fallback suggestions."""
    return await service.search(
        params, request.state.correlation_id, groq_refresh or nocache
    )


@router.get("/combined", response_model=CombinedSearchResponse)
async def search_combined(
    params: Annotated[CombinedSearchParams, Depends()],
    request: Request,
    service: Annotated[CombinedSearchOrchestrator, Depends(get_combined_search)],
) -> CombinedSearchResponse:
    """Return flights and destination-matched hotels with bundle pairs."""
    return await service.search(params, request.state.correlation_id)


@router.get("/suggestions", response_model=SuggestionsResponse)
async def search_suggestions(
    params: Annotated[SuggestionsParams, Depends()],
    request: Request,
    service: Annotated[SuggestionsService, Depends(get_suggestions)],
) -> SuggestionsResponse:
    """Return airport and destination autocomplete suggestions."""
    return await service.search(params, request.state.correlation_id)
