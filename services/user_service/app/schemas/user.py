"""Validated User Service request and response models."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, ClassVar, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from ..db.models import SearchType


def _today_utc() -> date:
    return datetime.now(UTC).date()


def _normalize_timestamp(value: object) -> object:
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


class ProfileUpdate(BaseModel):
    """Fields that an authenticated user may update on their profile."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    preferred_currency: (
        Annotated[str, StringConstraints(min_length=3, max_length=3)] | None
    ) = None
    preferred_language: (
        Annotated[str, StringConstraints(min_length=2, max_length=35)] | None
    ) = None
    notification_opt_in: bool | None = None

    @model_validator(mode="after")
    def normalize_preferences(self) -> ProfileUpdate:
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.preferred_currency is not None:
            currency = self.preferred_currency.strip().upper()
            if not re.fullmatch(r"[A-Z]{3}", currency):
                raise ValueError(
                    "preferred_currency must be a three-letter ISO 4217 code"
                )
            self.preferred_currency = currency
        if self.preferred_language is not None:
            language = self.preferred_language.strip()
            if not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", language):
                raise ValueError("preferred_language must be an IETF language tag")
            self.preferred_language = language
        return self


class ProfileResponse(BaseModel):
    """Safe profile projection for the authenticated user."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    user_id: UUID
    preferred_currency: str
    preferred_language: str
    notification_opt_in: bool
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def timestamps_are_utc(cls, value: object) -> object:
        return _normalize_timestamp(value)


class FlightCriteria(BaseModel):
    """Supported flight search query criteria."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    origin: Annotated[str, StringConstraints(min_length=3, max_length=3)]
    destination: Annotated[str, StringConstraints(min_length=3, max_length=3)]
    departure_date: date
    return_date: date | None = None
    travellers: int = Field(default=1, ge=1, le=9)
    cabin_class: Literal["ECONOMY", "PREMIUM_ECONOMY", "BUSINESS", "FIRST"] | None = (
        None
    )
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    airline: Annotated[str, StringConstraints(min_length=2, max_length=3)] | None = None
    max_stops: int | None = Field(default=None, ge=0, le=5)
    sort: Literal["price", "departure", "duration"] = "departure"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @field_validator("origin", "destination", mode="before")
    @classmethod
    def normalize_airport_code(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("cabin_class", mode="before")
    @classmethod
    def normalize_cabin_class(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def normalize_and_validate(self) -> FlightCriteria:
        self.origin = self.origin.strip().upper()
        self.destination = self.destination.strip().upper()
        if self.origin == self.destination:
            raise ValueError("origin and destination must differ")
        if self.departure_date < _today_utc():
            raise ValueError("departure_date must not be in the past")
        if self.return_date is not None and self.return_date <= self.departure_date:
            raise ValueError("return_date must be later than departure_date")
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price must not exceed max_price")

        if self.airline is not None:
            self.airline = self.airline.strip().upper()
        return self


class HotelCriteria(BaseModel):
    """Supported hotel search query criteria."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    destination: Annotated[str, StringConstraints(min_length=2, max_length=120)]
    check_in: date
    check_out: date
    rooms: int = Field(default=1, ge=1, le=5)
    guests: int = Field(default=1, ge=1, le=20)
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    min_star_rating: Decimal | None = Field(default=None, ge=1, le=5)
    guest_rating_min: Decimal | None = Field(default=None, ge=0, le=5)
    refundable_only: bool | None = None
    amenities: list[str] = Field(default_factory=list)
    sort: Literal["price", "rating", "distance"] = "price"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @model_validator(mode="after")
    def normalize_and_validate(self) -> HotelCriteria:
        self.destination = self.destination.strip()
        if not self.destination:
            raise ValueError("destination must not be blank")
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
            {item.strip().lower() for item in self.amenities if item.strip()}
        )
        return self


class HolidayCriteria(BaseModel):
    """Supported holiday package search query criteria."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    destination: (
        Annotated[str, StringConstraints(min_length=2, max_length=120)] | None
    ) = None
    start_date: date | None = None
    flexible: bool | None = None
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
    travellers: int = Field(default=1, ge=1, le=9)
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    rating_min: Decimal | None = Field(default=None, ge=0, le=5)
    package_type: (
        Annotated[str, StringConstraints(min_length=1, max_length=50)] | None
    ) = None
    sort: Literal["price", "rating"] = "price"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @field_validator("season_tag", mode="before")
    @classmethod
    def normalize_season_tag(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def normalize_and_validate(self) -> HolidayCriteria:
        if self.destination is not None:
            self.destination = self.destination.strip()
            if not self.destination:
                raise ValueError("destination must not be blank")
        if self.start_date is not None and self.start_date < _today_utc():
            raise ValueError("start_date must not be in the past")
        if (
            self.min_price is not None
            and self.max_price is not None
            and self.min_price > self.max_price
        ):
            raise ValueError("min_price must not exceed max_price")
        if self.package_type is not None:
            self.package_type = self.package_type.strip().upper()
        return self


class CombinedCriteria(BaseModel):
    """Supported combined flight and hotel query criteria."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    origin: Annotated[str, StringConstraints(min_length=3, max_length=3)]
    destination: Annotated[str, StringConstraints(min_length=3, max_length=3)]
    departure_date: date
    return_date: date | None = None
    travellers: int = Field(default=1, ge=1, le=9)
    rooms: int = Field(default=1, ge=1, le=5)

    @field_validator("origin", "destination", mode="before")
    @classmethod
    def normalize_airport_code(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @model_validator(mode="after")
    def normalize_and_validate(self) -> CombinedCriteria:
        self.origin = self.origin.strip().upper()
        self.destination = self.destination.strip().upper()
        if self.origin == self.destination:
            raise ValueError("origin and destination must differ")
        if self.departure_date < _today_utc():
            raise ValueError("departure_date must not be in the past")
        if self.return_date is not None and self.return_date <= self.departure_date:
            raise ValueError("return_date must be later than departure_date")
        return self


CriteriaModel = FlightCriteria | HotelCriteria | HolidayCriteria | CombinedCriteria
_CRITERIA_MODELS: dict[SearchType, type[BaseModel]] = {
    SearchType.FLIGHT: FlightCriteria,
    SearchType.HOTEL: HotelCriteria,
    SearchType.HOLIDAY: HolidayCriteria,
    SearchType.COMBINED: CombinedCriteria,
}


def validate_search_parameters(
    search_type: SearchType, parameters: dict[str, object]
) -> dict[str, object]:
    """Validate, normalize, and JSON-serialize criteria for its search type."""
    model = _CRITERIA_MODELS[search_type].model_validate(parameters)
    return model.model_dump(mode="json", exclude_none=True)


class SavedSearchCreate(BaseModel):
    """Create request for a saved search."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    display_name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    search_type: SearchType
    search_parameters: dict[str, object]

    @model_validator(mode="after")
    def normalize_name(self) -> SavedSearchCreate:
        self.display_name = self.display_name.strip()
        if not self.display_name:
            raise ValueError("display_name must not be blank")
        self.search_parameters = validate_search_parameters(
            self.search_type, self.search_parameters
        )
        return self


class SavedSearchUpdate(BaseModel):
    """Partial update to a saved search; owner and ID are never writable."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    display_name: (
        Annotated[str, StringConstraints(min_length=1, max_length=120)] | None
    ) = None
    search_type: SearchType | None = None
    search_parameters: dict[str, object] | None = None

    @model_validator(mode="after")
    def normalize_name(self) -> SavedSearchUpdate:
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.display_name is not None:
            self.display_name = self.display_name.strip()
            if not self.display_name:
                raise ValueError("display_name must not be blank")
        return self


class SavedSearchResponse(BaseModel):
    """Saved search safe API projection."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    search_type: SearchType
    display_name: str
    search_parameters: dict[str, object]
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def timestamps_are_utc(cls, value: object) -> object:
        return _normalize_timestamp(value)


class SavedSearchPage(BaseModel):
    """Paginated collection response."""

    items: list[SavedSearchResponse]
    page: int
    page_size: int
    total: int
    pages: int
