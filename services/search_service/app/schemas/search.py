"""Validated Search API parameters and normalized response models."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

HolidaySeasonTag = Literal[
    "spring", "summer", "autumn", "winter", "city", "beach", "family", "romantic"
]


def _today_utc() -> date:
    return datetime.now(UTC).date()


class PaginationQuery(BaseModel):
    """Bounded pagination shared by collection searches."""

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class FlightSearchParams(PaginationQuery):
    """Filters accepted by flight search."""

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
    sort: Literal["price", "departure", "duration"] = "departure"

    @model_validator(mode="after")
    def validate_search(self) -> FlightSearchParams:
        """Normalize route fields and reject invalid dates and price bounds."""
        self.origin = self.origin.strip().upper()
        self.destination = self.destination.strip().upper()
        if self.origin == self.destination:
            raise ValueError("origin and destination must differ")
        if self.departure_date < _today_utc():
            raise ValueError("departure_date must not be in the past")
        if self.return_date is not None:
            if self.return_date <= self.departure_date:
                raise ValueError("return_date must be later than departure_date")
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
    """Filters accepted by hotel search."""

    destination: str = Field(min_length=2, max_length=120)
    check_in: date
    check_out: date
    rooms: int = Field(default=1, ge=1, le=5)
    guests: int = Field(default=1, ge=1, le=20)
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    min_star_rating: Decimal | None = Field(default=None, ge=1, le=5)
    guest_rating_min: Decimal | None = Field(default=None, ge=0, le=5)
    refundable_only: bool | None = None
    amenities: list[str] | None = None
    sort: Literal["price", "rating", "distance"] = "price"

    @model_validator(mode="after")
    def validate_stay(self) -> HotelSearchParams:
        """Require future stay dates, non-empty destination, and valid prices."""
        self.destination = self.destination.strip()
        if self.check_in < _today_utc():
            raise ValueError("check_in must not be in the past")
        if self.check_in >= self.check_out:
            raise ValueError("check_out must be later than check_in")
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price must not exceed max_price")
        self.amenities = sorted(
            {value.strip().lower() for value in (self.amenities or []) if value.strip()}
        )
        return self


class HolidaySearchParams(PaginationQuery):
    """Filters accepted by holiday-package search."""

    destination: str | None = Field(default=None, min_length=2, max_length=120)
    start_date: date | None = None
    duration_days: int | None = Field(default=None, ge=1, le=60)
    travellers: int = Field(default=1, ge=1, le=9)
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    rating_min: Decimal | None = Field(default=None, ge=0, le=5)
    package_type: str | None = Field(default=None, min_length=1, max_length=50)
    flexible: bool | None = None
    season_tag: HolidaySeasonTag | None = None
    sort: Literal["price", "rating"] = "price"

    @field_validator("season_tag", mode="before")
    @classmethod
    def normalize_season_tag(cls, value: object) -> object:
        """Normalize the finite tag vocabulary before Literal validation."""
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_filters(self) -> HolidaySearchParams:
        """Reject past dates and contradictory price bounds."""
        if self.start_date is not None and self.start_date < _today_utc():
            raise ValueError("start_date must not be in the past")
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


class CombinedSearchParams(BaseModel):
    """Criteria shared by the outbound flight and hotel bundle search."""

    origin: str = Field(min_length=3, max_length=3)
    destination: str = Field(min_length=3, max_length=3)
    departure_date: date
    return_date: date | None = None
    travellers: int = Field(default=1, ge=1, le=9)
    rooms: int = Field(default=1, ge=1, le=5)

    @model_validator(mode="after")
    def validate_search(self) -> CombinedSearchParams:
        """Reject self-routes and non-future travel dates."""
        self.origin = self.origin.strip().upper()
        self.destination = self.destination.strip().upper()
        if self.origin == self.destination:
            raise ValueError("origin and destination must differ")
        if self.departure_date < _today_utc():
            raise ValueError("departure_date must not be in the past")
        if self.return_date is not None:
            if self.return_date <= self.departure_date:
                raise ValueError("return_date must be later than departure_date")
        return self


class SuggestionsParams(BaseModel):
    """Autocomplete query and result bound."""

    q: str = Field(min_length=1, max_length=100)
    limit: int = Field(default=10, ge=1, le=20)

    @model_validator(mode="after")
    def normalize_query(self) -> SuggestionsParams:
        self.q = self.q.strip()
        if not self.q:
            raise ValueError("q must not be blank")
        return self


class AirportSummary(BaseModel):
    """Catalog-safe airport projection included in flight search results."""

    code: str
    name: str
    city: str
    country: str
    timezone: str


class FlightResult(BaseModel):
    """Catalog flight or bookable fictional AI flight demo."""

    source_item_id: UUID | str | None = None
    source: Literal["catalog", "ai_generated"] = "catalog"
    is_bookable: bool = True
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
    is_ai_generated: bool = False
    indicative_price: bool = False
    item_snapshot: dict[str, object] = Field(default_factory=dict)


class FlightRecommendation(BaseModel):
    """Bounded illustrative flight attributes without invented inventory data."""

    model_config = ConfigDict(extra="forbid", strict=True)

    departure_hour_utc: int = Field(ge=0, le=23)
    duration_minutes: int = Field(ge=30, le=1_500)
    stops: int = Field(ge=0, le=3)
    estimated_price_gbp: int = Field(ge=50, le=100_000)


class FlightRecommendationSet(BaseModel):
    """Validated list of illustrative flight ideas."""

    model_config = ConfigDict(extra="forbid", strict=True)

    recommendations: list[FlightRecommendation] = Field(min_length=1, max_length=5)


class HotelResult(BaseModel):
    """Catalog hotel or bookable fictional AI hotel demo."""

    source_item_id: UUID | str | None = None
    source: Literal["catalog", "ai_generated"] = "catalog"
    is_bookable: bool = True
    name: str
    city: str
    country: str | None
    address: str
    latitude: Decimal | None
    longitude: Decimal | None
    star_rating: Decimal | None
    guest_rating: Decimal | None
    description: str
    amenities: list[str]
    lowest_nightly_price: Decimal
    currency: str
    distance_km: float | None = None
    is_ai_generated: bool = False
    indicative_price: bool = False
    item_snapshot: dict[str, object] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def normalize_provenance(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        data = dict(value)
        source = data.get("source")
        if source is None:
            source = (
                "ai_generated"
                if str(data.get("source_item_id", "")).startswith("ai_")
                else "catalog"
            )
            data["source"] = source
        data.setdefault("is_ai_generated", source == "ai_generated")
        data.setdefault("is_bookable", True)
        return data


class HotelRecommendation(BaseModel):
    """A fictional stay idea with no asserted hotel inventory."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    highlights: list[str] = Field(min_length=1, max_length=8)
    estimated_nightly_price_gbp: int = Field(ge=30, le=100_000)


class HotelRecommendationSet(BaseModel):
    """Validated list of fictional hotel concepts."""

    model_config = ConfigDict(extra="forbid", strict=True)

    recommendations: list[HotelRecommendation] = Field(min_length=1, max_length=5)


class HolidayPackageResult(BaseModel):
    """Normalized Catalog or demo AI holiday package returned by Search."""

    id: UUID | str
    source: Literal["catalog", "ai_generated"] = "catalog"
    source_item_id: UUID | str
    is_bookable: bool = True
    is_ai_generated: bool = False
    name: str
    destination: str
    description: str
    duration_days: int
    price: Decimal
    currency: str = "GBP"
    rating: float
    package_type: str
    included_items: list[str]
    available_from: date
    available_to: date
    start_date: date | None = None
    end_date: date | None = None
    item_snapshot: dict[str, object] = Field(default_factory=dict)
    available_until: date | None = None
    is_featured: bool | None = None
    display_period: str | None = None
    flexible_dates: bool | None = None
    season_tags: str | None = None
    popularity_score: int | None = None
    indicative_price: bool = False

    @model_validator(mode="before")
    @classmethod
    def normalize_item_contract(cls, value: object) -> object:
        """Accept the existing Catalog contract and emit one stable package shape."""
        if not isinstance(value, dict):
            return value
        data = dict(value)
        item_id = data.get("id", data.get("source_item_id"))
        if item_id is not None:
            data.setdefault("id", item_id)
            data.setdefault("source_item_id", item_id)
        source = data.get("source")
        if source is None:
            source = "ai_generated" if str(item_id).startswith("ai_") else "catalog"
            data["source"] = source
        data.setdefault("is_ai_generated", source == "ai_generated")
        data["is_bookable"] = True
        available_from = data.get("available_from") or date.today()
        data["available_from"] = available_from
        available_to = data.get("available_to") or data.get("available_until")
        if available_to is None:
            available_to = available_from + timedelta(days=365)
        data["available_to"] = available_to
        data.setdefault("available_until", available_to)
        if not data.get("item_snapshot"):
            data["item_snapshot"] = {
                "type": "HOLIDAY",
                "id": str(item_id),
                "name": data.get("name", ""),
                "price": str(data.get("price", "")),
                "currency": data.get("currency", "GBP"),
            }
        return data


HolidayResult = HolidayPackageResult


class HolidayPackageData(BaseModel):
    """Provider draft before Search normalizes booking-critical data."""

    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1, max_length=120)
    destination: str | None = Field(default=None, min_length=2, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    duration_days: int | None = Field(default=None, ge=1, le=60)
    price: Decimal = Field(ge=100, le=100_000, max_digits=9, decimal_places=2)
    currency: str = "GBP"
    rating: float = Field(default=4.0, ge=3.0, le=5.0)
    package_type: str = "City Break"
    included_items: list[str] = Field(min_length=3, max_length=5)


class HolidayPackageDataSet(BaseModel):
    """Validated raw packages returned by the AI provider."""

    model_config = ConfigDict(extra="forbid")

    packages: list[HolidayPackageData] = Field(min_length=1, max_length=5)


class HolidayPackageResultSet(BaseModel):
    """Validated, identified packages ready for Search responses and caching."""

    packages: list[HolidayPackageResult] = Field(min_length=1, max_length=5)


class HolidayRecommendation(BaseModel):
    """Strict, catalog-independent recommendation generated by AI."""

    model_config = ConfigDict(extra="forbid", strict=True)

    destination: str = Field(min_length=2, max_length=120)
    title: str = Field(min_length=1, max_length=120)
    summary: str = Field(min_length=1, max_length=500)
    duration_days: int = Field(ge=1, le=60)
    season_tag: str | None = Field(default=None, min_length=1, max_length=40)
    highlights: list[str] = Field(min_length=1, max_length=8)
    estimated_price_gbp: int = Field(ge=100, le=100_000)


class HolidayRecommendationSet(BaseModel):
    """Validated and bounded list of generated holiday recommendations."""

    model_config = ConfigDict(extra="forbid", strict=True)

    recommendations: list[HolidayRecommendation] = Field(min_length=1, max_length=5)


class PageResponse[PageItem](BaseModel):
    """Stable paginated envelope for flight, hotel, and holiday search."""

    items: list[PageItem]
    page: int
    page_size: int
    total: int
    pages: int


class HolidaySearchResponse(PageResponse[HolidayResult]):
    """Catalog page plus its provenance and optional generated suggestions."""

    source: Literal["catalog", "groq", "mixed"] = "catalog"
    recommendations: list[HolidayRecommendation] = Field(default_factory=list)


class SearchBundle(BaseModel):
    """A matching flight and hotel without an unsafe cross-currency total."""

    flight: FlightResult
    hotel: HotelResult


class CombinedSearchResponse(BaseModel):
    """Flight and hotel candidates with compatible destination bundles."""

    flights: list[FlightResult]
    hotels: list[HotelResult]
    bundles: list[SearchBundle]


class Suggestion(BaseModel):
    """An airport or destination autocomplete suggestion."""

    type: Literal["airport", "destination"]
    value: str
    label: str
    code: str | None = None
    city: str | None = None
    country: str


class SuggestionsResponse(BaseModel):
    """Autocomplete results ordered by type and label."""

    items: list[Suggestion]


class ErrorDetail(BaseModel):
    """Safe API error detail shared with the other backend services."""

    code: str
    message: str
    details: dict[str, object] | list[dict[str, object]] = Field(default_factory=dict)
    correlation_id: str


class ErrorResponse(BaseModel):
    """Top-level safe error envelope."""

    error: ErrorDetail
