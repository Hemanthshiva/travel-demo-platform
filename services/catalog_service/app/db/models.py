"""SQLAlchemy models owned by the Catalog Service."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for Catalog Service tables."""


class Airport(Base):
    """A fictional airport available in the catalog."""

    __tablename__: str = "catalog_airports"
    __table_args__: tuple[object, ...] = (
        CheckConstraint("length(code) = 3", name="ck_catalog_airports_code_length"),
        Index("ix_catalog_airports_country_city", "country", "city"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    code: Mapped[str] = mapped_column(String(3), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    departing_flights: Mapped[list[Flight]] = relationship(
        back_populates="origin_airport", foreign_keys="Flight.origin_airport_id"
    )
    arriving_flights: Mapped[list[Flight]] = relationship(
        back_populates="destination_airport",
        foreign_keys="Flight.destination_airport_id",
    )


class Airline(Base):
    """A fictional airline available in the catalog."""

    __tablename__: str = "catalog_airlines"
    __table_args__: tuple[object, ...] = (
        CheckConstraint(
            "length(code) BETWEEN 2 AND 3", name="ck_catalog_airlines_code"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    code: Mapped[str] = mapped_column(String(3), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    flights: Mapped[list[Flight]] = relationship(back_populates="airline")


class Flight(Base):
    """A dated fictional flight inventory record."""

    __tablename__: str = "catalog_flights"
    __table_args__: tuple[object, ...] = (
        CheckConstraint(
            "origin_airport_id != destination_airport_id",
            name="ck_catalog_flights_distinct_airports",
        ),
        CheckConstraint(
            "arrival_time > departure_time", name="ck_catalog_flights_time"
        ),
        CheckConstraint("duration_minutes > 0", name="ck_catalog_flights_duration"),
        CheckConstraint("stops >= 0", name="ck_catalog_flights_stops"),
        CheckConstraint("available_seats >= 0", name="ck_catalog_flights_seats"),
        CheckConstraint("price >= 0", name="ck_catalog_flights_price"),
        CheckConstraint(
            "cabin_class IN ('ECONOMY', 'PREMIUM_ECONOMY', 'BUSINESS', 'FIRST')",
            name="ck_catalog_flights_cabin_class",
        ),
        UniqueConstraint(
            "airline_id",
            "flight_number",
            "departure_time",
            "cabin_class",
            name="uq_catalog_flights_identity",
        ),
        Index(
            "ix_catalog_flights_route_departure",
            "origin_airport_id",
            "destination_airport_id",
            "departure_time",
        ),
        Index("ix_catalog_flights_price", "price"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    airline_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("catalog_airlines.id", ondelete="RESTRICT"),
        nullable=False,
    )
    flight_number: Mapped[str] = mapped_column(String(12), nullable=False)
    origin_airport_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("catalog_airports.id", ondelete="RESTRICT"),
        nullable=False,
    )
    destination_airport_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("catalog_airports.id", ondelete="RESTRICT"),
        nullable=False,
    )
    departure_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    arrival_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    stops: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cabin_class: Mapped[str] = mapped_column(String(24), nullable=False)
    available_seats: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    airline: Mapped[Airline] = relationship(back_populates="flights")
    origin_airport: Mapped[Airport] = relationship(
        back_populates="departing_flights", foreign_keys=[origin_airport_id]
    )
    destination_airport: Mapped[Airport] = relationship(
        back_populates="arriving_flights", foreign_keys=[destination_airport_id]
    )


class Hotel(Base):
    """A fictional hotel listing."""

    __tablename__: str = "catalog_hotels"
    __table_args__: tuple[object, ...] = (
        CheckConstraint(
            "latitude BETWEEN -90 AND 90", name="ck_catalog_hotels_latitude"
        ),
        CheckConstraint(
            "longitude BETWEEN -180 AND 180", name="ck_catalog_hotels_longitude"
        ),
        CheckConstraint("star_rating BETWEEN 1 AND 5", name="ck_catalog_hotels_stars"),
        CheckConstraint(
            "guest_rating BETWEEN 0 AND 5", name="ck_catalog_hotels_guest_rating"
        ),
        Index("ix_catalog_hotels_city_country", "city", "country"),
        Index("ix_catalog_hotels_ratings", "star_rating", "guest_rating"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(100), nullable=False)
    address: Mapped[str] = mapped_column(String(240), nullable=False)
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6), nullable=False)
    star_rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)
    guest_rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    rooms: Mapped[list[Room]] = relationship(back_populates="hotel")
    amenities: Mapped[list[HotelAmenity]] = relationship(
        back_populates="hotel", cascade="all, delete-orphan"
    )


class HotelAmenity(Base):
    """A normalized hotel-to-amenity association used by catalog filters."""

    __tablename__: str = "catalog_hotel_amenities"
    __table_args__: tuple[object, ...] = (
        Index("ix_catalog_hotel_amenities_amenity", "amenity"),
    )

    hotel_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("catalog_hotels.id", ondelete="CASCADE"),
        primary_key=True,
    )
    amenity: Mapped[str] = mapped_column(String(50), primary_key=True)
    hotel: Mapped[Hotel] = relationship(back_populates="amenities")


class Room(Base):
    """Room inventory and nightly price for a hotel."""

    __tablename__: str = "catalog_rooms"
    __table_args__: tuple[object, ...] = (
        CheckConstraint("capacity > 0", name="ck_catalog_rooms_capacity"),
        CheckConstraint("nightly_price >= 0", name="ck_catalog_rooms_price"),
        CheckConstraint("available_rooms >= 0", name="ck_catalog_rooms_availability"),
        CheckConstraint("length(currency) = 3", name="ck_catalog_rooms_currency"),
        Index("ix_catalog_rooms_hotel_price", "hotel_id", "nightly_price"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    hotel_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("catalog_hotels.id", ondelete="CASCADE"),
        nullable=False,
    )
    room_type: Mapped[str] = mapped_column(String(80), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    nightly_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    refundable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    available_rooms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hotel: Mapped[Hotel] = relationship(back_populates="rooms")


class HolidayPackage(Base):
    """A fictional holiday package with an advertised availability window."""

    __tablename__: str = "catalog_holiday_packages"
    __table_args__: tuple[object, ...] = (
        CheckConstraint("duration_days > 0", name="ck_catalog_packages_duration"),
        CheckConstraint("price >= 0", name="ck_catalog_packages_price"),
        CheckConstraint("rating BETWEEN 0 AND 5", name="ck_catalog_packages_rating"),
        CheckConstraint(
            "available_until IS NULL OR available_from IS NULL "
            + "OR available_until >= available_from",
            name="ck_catalog_packages_availability_window",
        ),
        Index("ix_catalog_packages_destination", "destination"),
        Index("ix_catalog_packages_price_rating", "price", "rating"),
        Index(
            "ix_catalog_packages_featured_popularity",
            "is_featured",
            "popularity_score",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    destination: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD")
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)
    package_type: Mapped[str] = mapped_column(String(50), nullable=False)
    included_items: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    available_from: Mapped[date | None] = mapped_column(Date)
    available_until: Mapped[date | None] = mapped_column(Date)
    is_featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    display_period: Mapped[str | None] = mapped_column(String(80))
    flexible_dates: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    season_tags: Mapped[str | None] = mapped_column(String(240))
    popularity_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Promotion(Base):
    """A fictional catalog promotion code."""

    __tablename__: str = "catalog_promotions"
    __table_args__: tuple[object, ...] = (
        CheckConstraint(
            "discount_type IN ('PERCENTAGE', 'FIXED')",
            name="ck_catalog_promotions_discount_type",
        ),
        CheckConstraint(
            "discount_value > 0", name="ck_catalog_promotions_discount_value"
        ),
        CheckConstraint(
            "discount_type != 'PERCENTAGE' OR discount_value <= 100",
            name="ck_catalog_promotions_percentage",
        ),
        CheckConstraint(
            "valid_until >= valid_from", name="ck_catalog_promotions_validity"
        ),
        CheckConstraint(
            "usage_limit IS NULL OR usage_limit >= 0",
            name="ck_catalog_promotions_usage_limit",
        ),
        Index(
            "ix_catalog_promotions_active_validity",
            "active",
            "valid_from",
            "valid_until",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(240), nullable=False)
    discount_type: Mapped[str] = mapped_column(String(16), nullable=False)
    discount_value: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    valid_until: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    usage_limit: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CatalogBookingReservation(Base):
    """Durable reservation state and inventory allocations owned by Catalog."""

    __tablename__: str = "catalog_booking_reservation"
    __table_args__: tuple[object, ...] = (
        CheckConstraint(
            "status IN ('ACTIVE', 'CONFIRMED', 'RELEASED')",
            name="ck_catalog_booking_reservation_status",
        ),
        UniqueConstraint("booking_id", name="uq_catalog_booking_reservation_booking"),
        UniqueConstraint(
            "idempotency_key", name="uq_catalog_booking_reservation_idempotency"
        ),
        UniqueConstraint(
            "confirm_idempotency_key",
            name="uq_catalog_booking_reservation_confirm_key",
        ),
        UniqueConstraint(
            "release_idempotency_key",
            name="uq_catalog_booking_reservation_release_key",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    booking_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    confirm_idempotency_key: Mapped[str | None] = mapped_column(String(128))
    release_idempotency_key: Mapped[str | None] = mapped_column(String(128))
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ACTIVE")
    item_allocations: Mapped[list[dict[str, object]]] = mapped_column(
        JSON, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
