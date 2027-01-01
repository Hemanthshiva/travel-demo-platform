"""Read-only orchestration for compatible flight and hotel combinations."""

from __future__ import annotations

from datetime import timedelta

from ..clients.catalog import CatalogReader
from ..clients.groq_client import SearchRecommender
from ..core.cache import JSONCache
from ..core.config import settings
from ..schemas.search import (
    CombinedSearchParams,
    CombinedSearchResponse,
    FlightSearchParams,
    HotelResult,
    HotelSearchParams,
    SearchBundle,
)
from .flight_search import FlightSearchService
from .hotel_search import HotelSearchService


class CombinedSearchOrchestrator:
    """Match outbound flight destination cities to hotel destinations."""

    def __init__(
        self,
        catalog: CatalogReader,
        cache: JSONCache,
        flight_ttl_seconds: int,
        hotel_ttl_seconds: int,
        recommender: SearchRecommender | None = None,
        ai_enabled: bool = False,
        ai_cache_ttl_seconds: int | None = None,
        max_results_before_fallback: int | None = None,
    ) -> None:
        self._catalog = catalog
        ai_cache_ttl = (
            ai_cache_ttl_seconds
            if ai_cache_ttl_seconds is not None
            else settings.groq_cache_ttl_hours * 3600
        )
        minimum_results = (
            max_results_before_fallback
            if max_results_before_fallback is not None
            else settings.groq_min_results_before_fallback
        )
        self._flights = FlightSearchService(
            catalog,
            cache,
            flight_ttl_seconds,
            recommender,
            ai_enabled=ai_enabled,
            ai_cache_ttl_seconds=ai_cache_ttl,
            max_results_before_fallback=minimum_results,
        )
        self._hotels = HotelSearchService(
            catalog,
            cache,
            hotel_ttl_seconds,
            recommender,
            ai_enabled=ai_enabled,
            ai_cache_ttl_seconds=ai_cache_ttl,
            max_results_before_fallback=minimum_results,
        )

    async def search(
        self, params: CombinedSearchParams, correlation_id: str
    ) -> CombinedSearchResponse:
        """Return candidate flights, hotels, and destination-compatible pairs."""
        flight_params = FlightSearchParams(
            origin=params.origin,
            destination=params.destination,
            departure_date=params.departure_date,
            return_date=params.return_date,
            travellers=params.travellers,
            page=1,
            page_size=100,
            sort="price",
        )
        flight_page = await self._flights.search(
            flight_params, correlation_id, nocache=True
        )
        flights = flight_page.items
        hotels_by_city: dict[str, HotelResult] = {}
        check_out = params.return_date or params.departure_date + timedelta(days=1)
        city_names = sorted(
            {flight.destination.city for flight in flights}, key=str.casefold
        )

        for city in city_names:
            hotel_params = HotelSearchParams(
                destination=city,
                check_in=params.departure_date,
                check_out=check_out,
                rooms=params.rooms,
                guests=params.travellers,
                page=1,
                page_size=100,
                sort="price",
            )
            hotel_page = await self._hotels.search(
                hotel_params, correlation_id, nocache=True
            )
            for hotel in hotel_page.items:
                hotel_key = f"{hotel.city.casefold()}:{hotel.name.casefold()}"
                hotels_by_city[hotel_key] = hotel

        hotels = sorted(
            hotels_by_city.values(),
            key=lambda hotel: (
                hotel.city.casefold(),
                hotel.lowest_nightly_price,
                hotel.name.casefold(),
            ),
        )
        hotels_by_destination = {
            city.casefold(): [
                hotel for hotel in hotels if hotel.city.casefold() == city.casefold()
            ]
            for city in city_names
        }
        bundles: list[SearchBundle] = []
        for flight in flights:
            for hotel in hotels_by_destination.get(
                flight.destination.city.casefold(), []
            ):
                if flight.currency == hotel.currency:
                    bundles.append(SearchBundle(flight=flight, hotel=hotel))
        bundles.sort(key=_bundle_sort_key)
        return CombinedSearchResponse(
            flights=flights,
            hotels=hotels,
            bundles=bundles,
        )


def _bundle_sort_key(bundle: SearchBundle) -> tuple[object, ...]:
    """Keep bundle output deterministic without summing unlike currencies."""
    return (
        bundle.flight.price,
        bundle.flight.departure_time,
        bundle.flight.flight_number,
        bundle.hotel.city.casefold(),
        bundle.hotel.lowest_nightly_price,
        bundle.hotel.name.casefold(),
    )
