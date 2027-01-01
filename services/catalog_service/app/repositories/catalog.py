"""Typed catalog queries and filtering logic."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import NamedTuple, cast
from uuid import UUID

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from ..db.models import (
    Airline,
    Airport,
    Flight,
    HolidayPackage,
    Hotel,
    HotelAmenity,
    Promotion,
    Room,
)
from ..schemas.catalog import (
    AirportSearchParams,
    FlightSearchParams,
    HolidayCollectionParams,
    HolidaySearchParams,
    HotelSearchParams,
    PromotionSearchParams,
)


class HotelSearchRow(NamedTuple):
    """A hotel paired with its lowest matching bookable room and price."""

    hotel: Hotel
    source_item_id: UUID
    lowest_price: Decimal
    currency: str


def _season_for_date(value: date) -> str:
    """Map a requested date to a broad northern-hemisphere travel season."""
    if value.month in (3, 4, 5):
        return "spring"
    if value.month in (6, 7, 8):
        return "summer"
    if value.month in (9, 10, 11):
        return "autumn"
    return "winter"


class CatalogRepository:
    """Owns read-only database access for catalog HTTP routes."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def booking_item(
        self, item_type: str, item_id: UUID
    ) -> Flight | Room | HolidayPackage | None:
        """Look up a booking item and load only Catalog-owned descriptive data."""
        if item_type == "FLIGHT":
            statement = (
                select(Flight)
                .where(Flight.id == item_id)
                .options(
                    joinedload(Flight.airline),
                    joinedload(Flight.origin_airport),
                    joinedload(Flight.destination_airport),
                )
            )
            return self._session.scalar(statement)
        if item_type == "HOTEL":
            room_statement = (
                select(Room)
                .where(Room.id == item_id)
                .options(joinedload(Room.hotel).selectinload(Hotel.amenities))
            )
            return self._session.scalar(room_statement)
        return self._session.scalar(
            select(HolidayPackage).where(HolidayPackage.id == item_id)
        )

    def list_airports(self, params: AirportSearchParams) -> tuple[list[Airport], int]:
        filters: list[ColumnElement[bool]] = []
        if params.query:
            term = params.query.strip().lower()
            filters.append(
                or_(
                    func.lower(Airport.code).contains(term),
                    func.lower(Airport.name).contains(term),
                    func.lower(Airport.city).contains(term),
                )
            )
        if params.country:
            filters.append(func.lower(Airport.country).contains(params.country.lower()))

        total = (
            self._session.scalar(select(func.count(Airport.id)).where(*filters)) or 0
        )
        statement = (
            select(Airport)
            .where(*filters)
            .order_by(Airport.code)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        return list(self._session.scalars(statement)), total

    def airport_by_code(self, code: str) -> Airport | None:
        """Look up an airport by its public IATA-style code."""
        return self._session.scalar(
            select(Airport).where(func.upper(Airport.code) == code.upper())
        )

    def search_flights(self, params: FlightSearchParams) -> tuple[list[Flight], int]:
        departure_start = datetime.combine(params.departure_date, time.min, tzinfo=UTC)
        end_date = params.return_date or params.departure_date
        departure_end = datetime.combine(
            end_date + timedelta(days=1), time.min, tzinfo=UTC
        )
        filters: list[ColumnElement[bool]] = [
            Flight.origin_airport.has(func.upper(Airport.code) == params.origin),
            Flight.destination_airport.has(
                func.upper(Airport.code) == params.destination
            ),
            Flight.departure_time >= departure_start,
            Flight.departure_time < departure_end,
            Flight.available_seats >= params.travellers,
        ]
        if params.cabin_class:
            filters.append(func.upper(Flight.cabin_class) == params.cabin_class)
        if params.min_price is not None:
            filters.append(Flight.price >= params.min_price)
        if params.max_price is not None:
            filters.append(Flight.price <= params.max_price)
        if params.airline:
            filters.append(
                Flight.airline.has(func.upper(Airline.code) == params.airline)
            )
        if params.max_stops is not None:
            filters.append(Flight.stops <= params.max_stops)

        total = self._session.scalar(select(func.count(Flight.id)).where(*filters)) or 0
        sort_columns = {
            "price": (Flight.price, Flight.departure_time),
            "duration": (Flight.duration_minutes, Flight.departure_time),
            "departure": (Flight.departure_time, Flight.price),
        }
        statement = (
            select(Flight)
            .where(*filters)
            .options(
                joinedload(Flight.airline),
                joinedload(Flight.origin_airport),
                joinedload(Flight.destination_airport),
            )
            .order_by(*sort_columns[params.sort], Flight.id)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        return list(self._session.scalars(statement)), total

    def search_hotels(
        self, params: HotelSearchParams
    ) -> tuple[list[HotelSearchRow], int]:
        room_filters: list[ColumnElement[bool]] = [
            Room.available_rooms >= params.rooms,
            Room.capacity * params.rooms >= params.guests,
        ]
        if params.min_price is not None:
            room_filters.append(Room.nightly_price >= params.min_price)
        if params.max_price is not None:
            room_filters.append(Room.nightly_price <= params.max_price)
        if params.refundable is not None:
            room_filters.append(Room.refundable.is_(params.refundable))

        ranked_rooms = (
            select(
                Room.hotel_id.label("hotel_id"),
                Room.id.label("room_id"),
                Room.nightly_price.label("nightly_price"),
                Room.currency.label("currency"),
                func.row_number()
                .over(
                    partition_by=Room.hotel_id,
                    order_by=(Room.nightly_price, Room.id),
                )
                .label("room_rank"),
            )
            .where(*room_filters)
            .subquery()
        )
        hotel_filters: list[ColumnElement[bool]] = [
            or_(
                func.lower(Hotel.city).contains(params.destination.lower()),
                func.lower(Hotel.country).contains(params.destination.lower()),
            ),
            ranked_rooms.c.room_rank == 1,
        ]
        if params.min_stars is not None:
            hotel_filters.append(Hotel.star_rating >= params.min_stars)
        if params.min_guest_rating is not None:
            hotel_filters.append(Hotel.guest_rating >= params.min_guest_rating)
        for amenity in params.amenity:
            hotel_filters.append(
                exists(
                    select(HotelAmenity.hotel_id).where(
                        HotelAmenity.hotel_id == Hotel.id,
                        func.lower(HotelAmenity.amenity) == amenity,
                    )
                )
            )

        total = (
            self._session.scalar(
                select(func.count(func.distinct(Hotel.id)))
                .join(ranked_rooms, ranked_rooms.c.hotel_id == Hotel.id)
                .where(*hotel_filters)
            )
            or 0
        )
        sort_columns = {
            "price": (ranked_rooms.c.nightly_price, Hotel.guest_rating.desc()),
            "guest_rating": (Hotel.guest_rating.desc(), ranked_rooms.c.nightly_price),
            "star_rating": (Hotel.star_rating.desc(), Hotel.guest_rating.desc()),
        }
        statement = (
            select(
                Hotel,
                ranked_rooms.c.room_id,
                ranked_rooms.c.nightly_price,
                ranked_rooms.c.currency,
            )
            .join(ranked_rooms, ranked_rooms.c.hotel_id == Hotel.id)
            .where(*hotel_filters)
            .options(selectinload(Hotel.amenities))
            .order_by(*sort_columns[params.sort], Hotel.id)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        rows = self._session.execute(statement).all()
        results = [
            HotelSearchRow(
                hotel, cast(UUID, room_id), cast(Decimal, price), cast(str, currency)
            )
            for hotel, room_id, price, currency in rows
        ]
        return results, total

    def search_holidays(
        self, params: HolidaySearchParams
    ) -> tuple[list[HolidayPackage], int]:
        filters: list[ColumnElement[bool]] = []
        if params.destination:
            filters.append(
                func.lower(HolidayPackage.destination).contains(
                    params.destination.lower()
                )
            )
        if params.flexible:
            filters.append(HolidayPackage.flexible_dates.is_(True))
            season_tag = params.season_tag or (
                _season_for_date(params.start_date) if params.start_date else None
            )
            if season_tag:
                normalized_tags = func.lower(HolidayPackage.season_tags)
                filters.append(
                    or_(
                        normalized_tags == season_tag,
                        normalized_tags.like(f"{season_tag},%"),
                        normalized_tags.like(f"%,{season_tag},%"),
                        normalized_tags.like(f"%,{season_tag}"),
                    )
                )
        elif params.start_date:
            filters.extend(
                [
                    or_(
                        HolidayPackage.available_from.is_(None),
                        HolidayPackage.available_from <= params.start_date,
                    ),
                    or_(
                        HolidayPackage.available_until.is_(None),
                        HolidayPackage.available_until >= params.start_date,
                    ),
                ]
            )
        if params.duration_days is not None:
            filters.append(HolidayPackage.duration_days == params.duration_days)
        if params.min_duration_days is not None:
            filters.append(HolidayPackage.duration_days >= params.min_duration_days)
        if params.max_duration_days is not None:
            filters.append(HolidayPackage.duration_days <= params.max_duration_days)
        if params.min_price is not None:
            filters.append(HolidayPackage.price >= params.min_price)
        if params.max_price is not None:
            filters.append(HolidayPackage.price <= params.max_price)
        if params.min_rating is not None:
            filters.append(HolidayPackage.rating >= params.min_rating)
        if params.package_type:
            filters.append(
                func.upper(HolidayPackage.package_type) == params.package_type
            )

        total = (
            self._session.scalar(select(func.count(HolidayPackage.id)).where(*filters))
            or 0
        )
        sort_columns = {
            "price": (HolidayPackage.price, HolidayPackage.rating.desc()),
            "rating": (HolidayPackage.rating.desc(), HolidayPackage.price),
            "duration": (HolidayPackage.duration_days, HolidayPackage.price),
        }
        statement = (
            select(HolidayPackage)
            .where(*filters)
            .order_by(*sort_columns[params.sort], HolidayPackage.id)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        return list(self._session.scalars(statement)), total

    def list_holiday_packages(
        self, params: HolidayCollectionParams, *, featured_only: bool
    ) -> tuple[list[HolidayPackage], int]:
        """Return featured or generally popular packages by popularity, then rating."""
        filters: list[ColumnElement[bool]] = []
        if featured_only:
            filters.append(HolidayPackage.is_featured.is_(True))
        total = (
            self._session.scalar(select(func.count(HolidayPackage.id)).where(*filters))
            or 0
        )
        statement = (
            select(HolidayPackage)
            .where(*filters)
            .order_by(
                HolidayPackage.popularity_score.desc(),
                HolidayPackage.rating.desc(),
                HolidayPackage.id,
            )
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        return list(self._session.scalars(statement)), total

    def list_promotions(
        self, params: PromotionSearchParams, now: datetime
    ) -> tuple[list[Promotion], int]:
        filters: Sequence[ColumnElement[bool]] = (
            Promotion.active.is_(True),
            Promotion.valid_from <= now,
            Promotion.valid_until >= now,
            or_(Promotion.usage_limit.is_(None), Promotion.usage_limit > 0),
        )
        total = (
            self._session.scalar(select(func.count(Promotion.id)).where(*filters)) or 0
        )
        statement = (
            select(Promotion)
            .where(*filters)
            .order_by(Promotion.code)
            .offset((params.page - 1) * params.page_size)
            .limit(params.page_size)
        )
        return list(self._session.scalars(statement)), total
