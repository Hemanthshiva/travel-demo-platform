"""Create Catalog Service catalog tables.

Revision ID: 0001_catalog_initial
Revises:
Create Date: 2026-10-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_catalog_initial"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the catalog schema."""
    op.create_table(
        "catalog_airports",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=3), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("country", sa.String(length=100), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.CheckConstraint("length(code) = 3", name="ck_catalog_airports_code_length"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index(
        "ix_catalog_airports_country_city",
        "catalog_airports",
        ["country", "city"],
    )

    op.create_table(
        "catalog_airlines",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=3), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.CheckConstraint(
            "length(code) BETWEEN 2 AND 3", name="ck_catalog_airlines_code"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    op.create_table(
        "catalog_hotels",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("city", sa.String(length=100), nullable=False),
        sa.Column("country", sa.String(length=100), nullable=False),
        sa.Column("address", sa.String(length=240), nullable=False),
        sa.Column("latitude", sa.Numeric(9, 6), nullable=False),
        sa.Column("longitude", sa.Numeric(9, 6), nullable=False),
        sa.Column("star_rating", sa.Numeric(2, 1), nullable=False),
        sa.Column("guest_rating", sa.Numeric(2, 1), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "latitude BETWEEN -90 AND 90", name="ck_catalog_hotels_latitude"
        ),
        sa.CheckConstraint(
            "longitude BETWEEN -180 AND 180", name="ck_catalog_hotels_longitude"
        ),
        sa.CheckConstraint(
            "star_rating BETWEEN 1 AND 5", name="ck_catalog_hotels_stars"
        ),
        sa.CheckConstraint(
            "guest_rating BETWEEN 0 AND 5", name="ck_catalog_hotels_guest_rating"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_catalog_hotels_city_country", "catalog_hotels", ["city", "country"]
    )
    op.create_index(
        "ix_catalog_hotels_ratings",
        "catalog_hotels",
        ["star_rating", "guest_rating"],
    )

    op.create_table(
        "catalog_holiday_packages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("destination", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("rating", sa.Numeric(2, 1), nullable=False),
        sa.Column("package_type", sa.String(length=50), nullable=False),
        sa.Column("included_items", sa.JSON(), nullable=False),
        sa.Column("available_from", sa.Date(), nullable=True),
        sa.Column("available_until", sa.Date(), nullable=True),
        sa.CheckConstraint("duration_days > 0", name="ck_catalog_packages_duration"),
        sa.CheckConstraint("price >= 0", name="ck_catalog_packages_price"),
        sa.CheckConstraint("rating BETWEEN 0 AND 5", name="ck_catalog_packages_rating"),
        sa.CheckConstraint(
            "available_until IS NULL OR available_from IS NULL "
            "OR available_until >= available_from",
            name="ck_catalog_packages_availability_window",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_catalog_packages_destination",
        "catalog_holiday_packages",
        ["destination"],
    )
    op.create_index(
        "ix_catalog_packages_price_rating",
        "catalog_holiday_packages",
        ["price", "rating"],
    )

    op.create_table(
        "catalog_promotions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("description", sa.String(length=240), nullable=False),
        sa.Column("discount_type", sa.String(length=16), nullable=False),
        sa.Column("discount_value", sa.Numeric(10, 2), nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("usage_limit", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "discount_type IN ('PERCENTAGE', 'FIXED')",
            name="ck_catalog_promotions_discount_type",
        ),
        sa.CheckConstraint(
            "discount_value > 0", name="ck_catalog_promotions_discount_value"
        ),
        sa.CheckConstraint(
            "discount_type != 'PERCENTAGE' OR discount_value <= 100",
            name="ck_catalog_promotions_percentage",
        ),
        sa.CheckConstraint(
            "valid_until >= valid_from", name="ck_catalog_promotions_validity"
        ),
        sa.CheckConstraint(
            "usage_limit IS NULL OR usage_limit >= 0",
            name="ck_catalog_promotions_usage_limit",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index(
        "ix_catalog_promotions_active_validity",
        "catalog_promotions",
        ["active", "valid_from", "valid_until"],
    )

    op.create_table(
        "catalog_flights",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("airline_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("flight_number", sa.String(length=12), nullable=False),
        sa.Column("origin_airport_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("destination_airport_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("departure_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("arrival_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("stops", sa.Integer(), nullable=False),
        sa.Column("cabin_class", sa.String(length=24), nullable=False),
        sa.Column("available_seats", sa.Integer(), nullable=False),
        sa.Column("price", sa.Numeric(10, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.CheckConstraint(
            "origin_airport_id != destination_airport_id",
            name="ck_catalog_flights_distinct_airports",
        ),
        sa.CheckConstraint(
            "arrival_time > departure_time", name="ck_catalog_flights_time"
        ),
        sa.CheckConstraint("duration_minutes > 0", name="ck_catalog_flights_duration"),
        sa.CheckConstraint("stops >= 0", name="ck_catalog_flights_stops"),
        sa.CheckConstraint("available_seats >= 0", name="ck_catalog_flights_seats"),
        sa.CheckConstraint("price >= 0", name="ck_catalog_flights_price"),
        sa.CheckConstraint(
            "cabin_class IN ('ECONOMY', 'PREMIUM_ECONOMY', 'BUSINESS', 'FIRST')",
            name="ck_catalog_flights_cabin_class",
        ),
        sa.ForeignKeyConstraint(
            ["airline_id"], ["catalog_airlines.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["origin_airport_id"], ["catalog_airports.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["destination_airport_id"],
            ["catalog_airports.id"],
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "airline_id",
            "flight_number",
            "departure_time",
            "cabin_class",
            name="uq_catalog_flights_identity",
        ),
    )
    op.create_index(
        "ix_catalog_flights_route_departure",
        "catalog_flights",
        ["origin_airport_id", "destination_airport_id", "departure_time"],
    )
    op.create_index("ix_catalog_flights_price", "catalog_flights", ["price"])

    op.create_table(
        "catalog_hotel_amenities",
        sa.Column("hotel_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("amenity", sa.String(length=50), nullable=False),
        sa.ForeignKeyConstraint(
            ["hotel_id"], ["catalog_hotels.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("hotel_id", "amenity"),
    )
    op.create_index(
        "ix_catalog_hotel_amenities_amenity",
        "catalog_hotel_amenities",
        ["amenity"],
    )

    op.create_table(
        "catalog_rooms",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("hotel_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("room_type", sa.String(length=80), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("nightly_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("refundable", sa.Boolean(), nullable=False),
        sa.Column("available_rooms", sa.Integer(), nullable=False),
        sa.CheckConstraint("capacity > 0", name="ck_catalog_rooms_capacity"),
        sa.CheckConstraint("nightly_price >= 0", name="ck_catalog_rooms_price"),
        sa.CheckConstraint(
            "available_rooms >= 0", name="ck_catalog_rooms_availability"
        ),
        sa.CheckConstraint("length(currency) = 3", name="ck_catalog_rooms_currency"),
        sa.ForeignKeyConstraint(
            ["hotel_id"], ["catalog_hotels.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_catalog_rooms_hotel_price", "catalog_rooms", ["hotel_id", "nightly_price"]
    )


def downgrade() -> None:
    """Drop Catalog Service tables in foreign-key-safe order."""
    op.drop_index("ix_catalog_rooms_hotel_price", table_name="catalog_rooms")
    op.drop_table("catalog_rooms")
    op.drop_index(
        "ix_catalog_hotel_amenities_amenity", table_name="catalog_hotel_amenities"
    )
    op.drop_table("catalog_hotel_amenities")
    op.drop_index("ix_catalog_flights_price", table_name="catalog_flights")
    op.drop_index("ix_catalog_flights_route_departure", table_name="catalog_flights")
    op.drop_table("catalog_flights")
    op.drop_index(
        "ix_catalog_promotions_active_validity", table_name="catalog_promotions"
    )
    op.drop_table("catalog_promotions")
    op.drop_index(
        "ix_catalog_packages_price_rating", table_name="catalog_holiday_packages"
    )
    op.drop_index(
        "ix_catalog_packages_destination", table_name="catalog_holiday_packages"
    )
    op.drop_table("catalog_holiday_packages")
    op.drop_index("ix_catalog_hotels_ratings", table_name="catalog_hotels")
    op.drop_index("ix_catalog_hotels_city_country", table_name="catalog_hotels")
    op.drop_table("catalog_hotels")
    op.drop_table("catalog_airlines")
    op.drop_index("ix_catalog_airports_country_city", table_name="catalog_airports")
    op.drop_table("catalog_airports")
