"""Validated catalog query and response schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class PaginationQuery(BaseModel):
    """Common bounded pagination parameters."""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class AirportSearchParams(PaginationQuery):
    """Airport list filters."""

    query: str | None = Field(default=None, min_length=1, max_length=120)
    country: str | None = Field(default=None, min_length=1, max_length=100)


class FlightSearchParams(PaginationQuery):
    """Flight search filters from the public catalog contract."""

    origin: str = Field(min_length=3, max_length=3)
    destination: str = Field(min_length=3, max_length=3)
    departure_date: date
    return_date: date | None = None
    travellers: int = Field(default=1, ge=1, le=9)
    cabin_class: str | None = Field(default=None, max_length=24)
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    airline: str | None = Field(default=None, min_length=2, max_length=3)
    max_stops: int | None = Field(default=None, ge=0, le=5)
    sort: Literal["price", "duration", "departure"] = "departure"

    @model_validator(mode="after")
    def validate_search(self) -> FlightSearchParams:
        """Reject contradictory routes, dates, and price ranges."""
        self.origin = self.origin.strip().upper()
        self.destination = self.destination.strip().upper()
        if self.origin == self.destination:
            raise ValueError("origin and destination must differ")
        if self.return_date is not None and self.return_date < self.departure_date:
            raise ValueError("return_date must not precede departure_date")
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price must not exceed max_price")
        if self.cabin_class is not None:
            self.cabin_class = self.cabin_class.strip().upper()
        if self.airline is not None:
            self.airline = self.airline.strip().upper()
        return self


class HotelSearchParams(PaginationQuery):
    """Hotel search filters, including repeatable amenity values."""

    destination: str = Field(min_length=2, max_length=120)
    check_in: date
    check_out: date
    rooms: int = Field(default=1, ge=1, le=10)
    guests: int = Field(default=1, ge=1, le=20)
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    min_stars: Decimal | None = Field(default=None, ge=1, le=5)
    min_guest_rating: Decimal | None = Field(default=None, ge=0, le=5)
    amenity: list[str] = Field(default_factory=list)
    refundable: bool | None = None
    sort: Literal["price", "guest_rating", "star_rating"] = "price"

    @model_validator(mode="after")
    def validate_stay(self) -> HotelSearchParams:
        """Ensure dates form a valid stay and prices are ordered."""
        if self.check_out <= self.check_in:
            raise ValueError("check_out must be later than check_in")
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price must not exceed max_price")
        self.destination = self.destination.strip()
        self.amenity = sorted(
            {value.strip().lower() for value in self.amenity if value.strip()}
        )
        return self


class HolidaySearchParams(PaginationQuery):
    """Holiday-package search filters."""

    destination: str | None = Field(default=None, min_length=2, max_length=120)
    start_date: date | None = None
    flexible: bool = False
    season_tag: (
        Literal[
            "spring",
            "summer",
            "autumn",
            "winter",
            "city",
            "beach",
            "family",
            "romantic",
        ]
        | None
    ) = None
    duration_days: int | None = Field(default=None, ge=1, le=60)
    min_duration_days: int | None = Field(default=None, ge=1, le=60)
    max_duration_days: int | None = Field(default=None, ge=1, le=60)
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    min_rating: Decimal | None = Field(default=None, ge=0, le=5)
    package_type: str | None = Field(default=None, min_length=1, max_length=50)
    sort: Literal["price", "rating", "duration"] = "price"

    @field_validator("season_tag", mode="before")
    @classmethod
    def normalize_season_tag(cls, value: object) -> object:
        """Normalize the supported tag vocabulary before Literal validation."""
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_filters(self) -> HolidaySearchParams:
        """Reject incompatible duration or price bounds."""
        if self.min_duration_days is not None and self.max_duration_days is not None:
            if self.min_duration_days > self.max_duration_days:
                raise ValueError("min_duration_days must not exceed max_duration_days")
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price must not exceed max_price")
        if self.destination is not None:
            self.destination = self.destination.strip()
        if self.package_type is not None:
            self.package_type = self.package_type.strip().upper()
        return self


class HolidayCollectionParams(PaginationQuery):
    """Pagination for featured and popular holiday collections."""


class PromotionSearchParams(PaginationQuery):
    """Pagination for currently active promotion codes."""


class AttributeResponse(BaseModel):
    """Base for ORM-backed response schemas."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)


class AirportResponse(AttributeResponse):
    """Public airport fields; internal database IDs are not exposed."""

    code: str
    name: str
    city: str
    country: str
    timezone: str


class AirportSummary(AttributeResponse):
    """Compact airport projection for flight search results."""

    code: str
    name: str
    city: str
    country: str
    timezone: str


class FlightResponse(BaseModel):
    """Public flight result with its Catalog booking selection identifier."""

    source_item_id: UUID
    flight_number: str
    airline_code: str
    airline_name: str
    origin: AirportSummary
    destination: AirportSummary
    departure_time: datetime
    arrival_time: datetime
    duration_minutes: int
    stops: int
    cabin_class: str
    available_seats: int
    price: Decimal
    currency: str


class HotelResponse(BaseModel):
    """Hotel result with the matching bookable room's Catalog identifier."""

    source_item_id: UUID
    name: str
    city: str
    country: str
    address: str
    latitude: Decimal
    longitude: Decimal
    star_rating: Decimal
    guest_rating: Decimal
    description: str
    amenities: list[str]
    lowest_nightly_price: Decimal
    currency: str


class HolidayPackageResponse(AttributeResponse):
    """Public holiday package result with its Catalog booking selection identifier."""

    source_item_id: UUID = Field(validation_alias="id")
    name: str
    destination: str
    description: str
    duration_days: int
    price: Decimal
    currency: str
    rating: Decimal
    package_type: str
    included_items: list[str]
    available_from: date | None
    available_until: date | None
    is_featured: bool
    display_period: str | None
    flexible_dates: bool
    season_tags: str | None
    popularity_score: int


class BookingItemResponse(BaseModel):
    """A priced, read-only booking quote for one catalog item."""

    item_type: Literal["FLIGHT", "HOTEL", "PACKAGE"]
    source_item_id: UUID
    display_name: str
    unit_price: Decimal
    currency: str
    total_price: Decimal
    start_date: date
    end_date: date
    item_snapshot: dict[str, object]


class BookingReservationItem(BaseModel):
    """Inventory line to reserve for a booking."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    item_type: Literal["FLIGHT", "HOTEL", "PACKAGE"]
    source_item_id: UUID
    quantity: int = Field(ge=1, le=9)


class BookingReservationRequest(BaseModel):
    """Catalog-only request to lock selected inventory atomically."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    booking_id: UUID
    items: list[BookingReservationItem] = Field(min_length=1, max_length=10)


class BookingReservationResponse(BaseModel):
    """Safe status of a booking-owned inventory reservation."""

    booking_id: UUID
    status: Literal["ACTIVE", "CONFIRMED", "RELEASED"]


class PromotionResponse(AttributeResponse):
    """Public active promotion fields."""

    code: str
    description: str
    discount_type: str
    discount_value: Decimal
    valid_from: datetime
    valid_until: datetime


class PageResponse[PageItem](BaseModel):
    """Consistent paginated response envelope for collection endpoints."""

    items: list[PageItem]
    page: int
    page_size: int
    total: int
    pages: int


def page_response[PageItem](
    items: list[PageItem], total: int, page: int, page_size: int
) -> PageResponse[PageItem]:
    """Build pagination metadata for a collection response."""
    pages = (total + page_size - 1) // page_size
    return PageResponse(
        items=items,
        page=page,
        page_size=page_size,
        total=total,
        pages=pages,
    )
