"""Strict request and response schemas for Booking Service."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..db.models import BookingItemType, BookingStatus, BookingType, TravellerType

Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
MockPaymentToken = Literal[
    "mock_success_token",
    "mock_declined_token",
    "mock_failed_token",
    "mock_timeout_token",
]


class StrictRequest(BaseModel):
    """Reject unknown inputs such as client-supplied totals and payment data."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")


class TravellerInput(StrictRequest):
    """Fictional traveller details accepted for a quote or allowed update."""

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    date_of_birth: date | None = None
    nationality: str | None = Field(default=None, min_length=2, max_length=3)
    traveller_type: TravellerType

    @model_validator(mode="after")
    def normalize_names(self) -> TravellerInput:
        self.first_name = self.first_name.strip()
        self.last_name = self.last_name.strip()
        if not self.first_name or not self.last_name:
            raise ValueError("Traveller names cannot be blank")
        if self.date_of_birth is not None and self.date_of_birth >= date.today():
            raise ValueError("date_of_birth must be in the past")
        if self.nationality is not None:
            self.nationality = self.nationality.strip().upper()
        return self


class DemoHolidayPackageSnapshot(StrictRequest):
    """Client-carried, explicitly fictional AI package used for demo quotes."""

    type: Literal["HOLIDAY"]
    id: str = Field(pattern=r"^ai_[0-9a-f]{32}$")
    name: str = Field(min_length=1, max_length=120)
    destination: str = Field(min_length=2, max_length=120)
    description: str = Field(min_length=1, max_length=500)
    duration_days: int = Field(ge=3, le=14)
    price: Money = Field(gt=0)
    currency: Literal["GBP"]
    rating: float = Field(ge=3.0, le=5.0)
    package_type: Literal[
        "Beach", "City Break", "Cultural", "Adventure", "All-Inclusive"
    ]
    included_items: list[str] = Field(min_length=3, max_length=5)
    available_from: date
    available_to: date
    start_date: date
    end_date: date
    is_demo: Literal[True]

    @model_validator(mode="after")
    def validate_demo_dates(self) -> DemoHolidayPackageSnapshot:
        today = date.today()
        if self.available_from < today or self.available_to < self.available_from:
            raise ValueError("Demo package availability dates are invalid")
        if self.available_to > today + timedelta(days=366):
            raise ValueError("Demo package availability must be within 12 months")
        if not (
            self.available_from <= self.start_date < self.end_date <= self.available_to
        ):
            raise ValueError("Demo package travel dates are outside availability")
        if (self.end_date - self.start_date).days != self.duration_days:
            raise ValueError("Demo package dates must match duration_days")
        return self


class DemoAirportSnapshot(StrictRequest):
    """Fictional airport fields frozen with an AI flight demo."""

    code: str = Field(min_length=3, max_length=3)
    name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=120)
    country: str = Field(min_length=1, max_length=120)
    timezone: str = Field(min_length=1, max_length=80)


class DemoFlightSnapshot(StrictRequest):
    """Self-contained fictional flight used for demo quotes and bookings."""

    type: Literal["FLIGHT"]
    id: str = Field(pattern=r"^ai_[0-9a-f]{32}$")
    flight_number: str = Field(min_length=1, max_length=24)
    airline_code: str = Field(min_length=2, max_length=3)
    airline_name: str = Field(min_length=1, max_length=120)
    origin: DemoAirportSnapshot
    destination: DemoAirportSnapshot
    departure_time: datetime
    arrival_time: datetime
    duration_minutes: int = Field(ge=30, le=1_500)
    stops: int = Field(ge=0, le=3)
    cabin_class: str = Field(min_length=1, max_length=24)
    price: Money = Field(gt=0)
    currency: Literal["GBP"]
    is_demo: Literal[True]

    @model_validator(mode="after")
    def validate_demo_flight(self) -> DemoFlightSnapshot:
        if self.departure_time.date() < date.today():
            raise ValueError("Demo flight departure must not be in the past")
        if self.arrival_time <= self.departure_time:
            raise ValueError("Demo flight arrival must follow departure")
        actual_duration = int(
            (self.arrival_time - self.departure_time).total_seconds() // 60
        )
        if actual_duration != self.duration_minutes:
            raise ValueError("Demo flight duration must match its itinerary")
        return self


class DemoHotelSnapshot(StrictRequest):
    """Self-contained fictional stay used for demo quotes and bookings."""

    type: Literal["HOTEL"]
    id: str = Field(pattern=r"^ai_[0-9a-f]{32}$")
    name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=2, max_length=120)
    country: str | None = Field(default=None, max_length=120)
    address: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=500)
    amenities: list[str] = Field(min_length=1, max_length=8)
    lowest_nightly_price: Money = Field(gt=0)
    currency: Literal["GBP"]
    check_in: date
    check_out: date
    is_demo: Literal[True]

    @model_validator(mode="after")
    def validate_demo_stay(self) -> DemoHotelSnapshot:
        if self.check_in < date.today() or self.check_out <= self.check_in:
            raise ValueError("Demo hotel stay dates are invalid")
        if (self.check_out - self.check_in).days > 60:
            raise ValueError("Demo hotel stay cannot exceed 60 nights")
        return self


class QuoteItemInput(StrictRequest):
    """One Catalog item or explicitly snapshotted AI demo travel item."""

    item_type: BookingItemType
    source_item_id: UUID | str
    quantity: int = Field(ge=1, le=9)
    item_snapshot: dict[str, object] | None = None

    @field_validator("source_item_id", mode="before")
    @classmethod
    def validate_source_item_id(cls, value: object) -> UUID | str:
        if isinstance(value, str) and value.startswith("ai_"):
            try:
                UUID(value[3:])
            except ValueError:
                raise ValueError("AI demo item IDs must contain a UUID") from None
            return value
        try:
            return value if isinstance(value, UUID) else UUID(str(value))
        except (TypeError, ValueError):
            raise ValueError("source_item_id must be a UUID or AI demo ID") from None

    @model_validator(mode="after")
    def validate_demo_selection(self) -> QuoteItemInput:
        is_demo = isinstance(self.source_item_id, str)
        if is_demo:
            expected_type = {
                BookingItemType.FLIGHT: "FLIGHT",
                BookingItemType.HOTEL: "HOTEL",
                BookingItemType.PACKAGE: "HOLIDAY",
            }[self.item_type]
            if (
                self.item_snapshot is None
                or self.item_snapshot.get("type") != expected_type
                or self.item_snapshot.get("id") != self.source_item_id
                or self.item_snapshot.get("is_demo") is not True
            ):
                raise ValueError("AI demo IDs require a matching demo item snapshot")
        if not is_demo and self.item_snapshot is not None:
            raise ValueError("Catalog item snapshots are supplied by Catalog")
        return self


class QuoteRequest(StrictRequest):
    """Ask Booking to validate inventory and calculate an expiring quote."""

    booking_type: BookingType
    items: list[QuoteItemInput] = Field(min_length=1, max_length=10)
    travellers: list[TravellerInput] = Field(min_length=1, max_length=9)
    start_date: date
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_composition(self) -> QuoteRequest:
        item_types = {item.item_type for item in self.items}
        expected = {
            BookingType.FLIGHT: {BookingItemType.FLIGHT},
            BookingType.HOTEL: {BookingItemType.HOTEL},
            BookingType.HOLIDAY: {BookingItemType.PACKAGE},
            BookingType.COMBINED: {BookingItemType.FLIGHT, BookingItemType.HOTEL},
        }[self.booking_type]
        if item_types != expected:
            raise ValueError("Items do not match booking_type")
        if self.end_date is not None and self.end_date < self.start_date:
            raise ValueError("end_date must not precede start_date")
        traveller_count = sum(
            traveller.traveller_type != TravellerType.INFANT
            for traveller in self.travellers
        )
        if any(
            item.item_type == BookingItemType.FLIGHT
            and item.quantity != len(self.travellers)
            for item in self.items
        ):
            raise ValueError("Flight quantity must match the traveller count")
        if any(
            item.item_type == BookingItemType.PACKAGE
            and item.quantity != traveller_count
            for item in self.items
        ):
            raise ValueError("Package quantity must match non-infant travellers")
        return self


class QuoteResponse(BaseModel):
    """Server-calculated quote returned to the authenticated owner."""

    quote_id: UUID
    items_snapshot: list[dict[str, object]]
    subtotal: Decimal
    promo_credit_max: Decimal
    total_amount: Decimal
    currency: str
    expires_at: datetime


class PaymentSelection(StrictRequest):
    """Supported demo-card, mock outcome, and promotional-credit selection."""

    method: Literal["MOCK_CARD", "PROMO_CREDIT", "COMBINED"]
    demo_card_id: UUID | None = None
    mock_payment_token: MockPaymentToken | None = None
    promotional_credit_amount: Money = Decimal("0.00")


class CreateBookingRequest(StrictRequest):
    """Create a booking from an owned quote and payment choice."""

    quote_id: UUID
    travellers: list[TravellerInput] | None = Field(
        default=None, min_length=1, max_length=9
    )
    payment: PaymentSelection
    contact_email: str | None = Field(default=None, max_length=254)


class BookingItemResponse(BaseModel):
    """Persisted frozen line item."""

    id: UUID
    item_type: BookingItemType
    source_item_id: UUID
    item_snapshot: dict[str, object]
    quantity: int
    unit_price: Decimal
    total_price: Decimal


class TravellerResponse(BaseModel):
    """Safe booking traveller projection."""

    id: UUID
    first_name: str
    last_name: str
    date_of_birth: date | None
    nationality: str | None
    traveller_type: TravellerType


class BookingResponse(BaseModel):
    """Owned booking with immutable selected-item price snapshots."""

    id: UUID
    booking_reference: str
    user_id: UUID
    booking_type: BookingType
    status: BookingStatus
    start_date: date
    end_date: date | None
    total_amount: Decimal
    promotional_credit_amount: Decimal
    payment_amount: Decimal
    currency: str
    cancellation_deadline: datetime
    contact_email: str | None
    created_at: datetime
    updated_at: datetime
    items: list[BookingItemResponse]
    travellers: list[TravellerResponse]


class BookingPage(BaseModel):
    """Paginated list of the caller's bookings."""

    items: list[BookingResponse]
    page: int
    page_size: int
    total: int
    pages: int


class BookingUpdateRequest(StrictRequest):
    """Update traveller/contact fields without changing purchased inventory."""

    travellers: list[TravellerInput] | None = Field(
        default=None, min_length=1, max_length=9
    )
    contact_email: str | None = Field(default=None, max_length=254)

    @model_validator(mode="after")
    def require_changes(self) -> BookingUpdateRequest:
        if self.travellers is None and self.contact_email is None:
            raise ValueError("At least one allowed booking field is required")
        return self


class CancelRequest(StrictRequest):
    """Optional cancellation reason; no arbitrary state or refund values."""

    reason: str | None = Field(default=None, max_length=250)


class RefundSummary(BaseModel):
    """Safe refund details returned by cancellation."""

    amount: Decimal
    currency: str
    status: str


class CancellationResponse(BaseModel):
    """Cancellation result, refundable amount, and restored promotion value."""

    cancelled_ref: str
    refund_amount: Decimal
    promo_restored: Decimal
    status: BookingStatus
