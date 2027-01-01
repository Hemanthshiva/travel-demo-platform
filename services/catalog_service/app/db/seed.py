"""Deterministically upsert fictional Catalog Service data."""

from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlalchemy.orm import Session

from ..core.config import settings
from .cache_invalidation import invalidate_groq_holiday_cache
from .models import (
    Airline,
    Airport,
    Flight,
    HolidayPackage,
    Hotel,
    HotelAmenity,
    Promotion,
    Room,
)
from .session import get_session_factory

_AIRPORTS = (
    (
        "LHR",
        "London Heathrow Demo Airport",
        "London",
        "United Kingdom",
        "Europe/London",
    ),
    ("LGW", "London Gatwick Demo Airport", "London", "United Kingdom", "Europe/London"),
    (
        "JFK",
        "New York Atlantic Demo Airport",
        "New York",
        "United States",
        "America/New_York",
    ),
    ("CDG", "Paris North Demo Airport", "Paris", "France", "Europe/Paris"),
    ("DXB", "Dubai Desert Demo Airport", "Dubai", "United Arab Emirates", "Asia/Dubai"),
    (
        "SIN",
        "Singapore Garden Demo Airport",
        "Singapore",
        "Singapore",
        "Asia/Singapore",
    ),
    ("NRT", "Tokyo Bay Demo Airport", "Tokyo", "Japan", "Asia/Tokyo"),
    ("FCO", "Rome Forum Demo Airport", "Rome", "Italy", "Europe/Rome"),
    ("BCN", "Barcelona Coast Demo Airport", "Barcelona", "Spain", "Europe/Madrid"),
    (
        "SFO",
        "San Francisco Pacific Demo Airport",
        "San Francisco",
        "United States",
        "America/Los_Angeles",
    ),
    ("KYO", "Kyoto Demo Airport", "Kyoto", "Japan", "Asia/Tokyo"),
    ("LIS", "Lisbon Atlantic Demo Airport", "Lisbon", "Portugal", "Europe/Lisbon"),
)
_AIRLINES = (
    ("NA", "Northstar Air"),
    ("MW", "Meridian Wings"),
    ("CS", "Cobalt Skies"),
    ("SA", "Solstice Airways"),
    ("AC", "Atlas Cloud Air"),
)
_ROUTES = (
    ("LHR", "JFK", 420, Decimal("520.00")),
    ("LHR", "CDG", 75, Decimal("95.00")),
    ("LGW", "DXB", 405, Decimal("390.00")),
    ("CDG", "SIN", 760, Decimal("610.00")),
    ("JFK", "DXB", 790, Decimal("720.00")),
    ("SIN", "NRT", 410, Decimal("330.00")),
    ("FCO", "BCN", 105, Decimal("125.00")),
    ("SFO", "JFK", 350, Decimal("280.00")),
    ("LHR", "KYO", 690, Decimal("580.00")),
    ("LHR", "LIS", 145, Decimal("135.00")),
)
_CABIN_CLASSES = ("ECONOMY", "PREMIUM_ECONOMY", "BUSINESS")
_HOTEL_CITIES = (
    ("London", "United Kingdom", Decimal("51.5072"), Decimal("-0.1276"), "GBP"),
    ("New York", "United States", Decimal("40.7128"), Decimal("-74.0060"), "USD"),
    ("Paris", "France", Decimal("48.8566"), Decimal("2.3522"), "EUR"),
    ("Dubai", "United Arab Emirates", Decimal("25.2048"), Decimal("55.2708"), "AED"),
    ("Singapore", "Singapore", Decimal("1.3521"), Decimal("103.8198"), "SGD"),
    ("Tokyo", "Japan", Decimal("35.6762"), Decimal("139.6503"), "JPY"),
)
_INSPIRED_TEST_HOTELS = (
    (
        "Kyoto",
        "Japan",
        Decimal("35.0116"),
        Decimal("135.7681"),
        "Kyoto Lantern House Demo Stay",
        "A fictional, quiet Kyoto stay for testing bookable hotel search and checkout.",
        ("wifi", "breakfast", "family_rooms"),
        Decimal("145.00"),
    ),
    (
        "Lisbon",
        "Portugal",
        Decimal("38.7223"),
        Decimal("-9.1393"),
        "Lisbon Courtyard Demo Stay",
        "A fictional Lisbon city stay for testing bookable hotel search and checkout.",
        ("wifi", "breakfast", "airport_shuttle"),
        Decimal("128.00"),
    ),
)
_AMENITIES = (
    "wifi",
    "breakfast",
    "pool",
    "gym",
    "airport_shuttle",
    "restaurant",
    "spa",
    "family_rooms",
)
_HOLIDAY_SEASONS = (
    ("autumn", "Autumn 2026", date(2026, 10, 1), date(2026, 12, 20)),
    ("winter", "Winter 2026–27", date(2026, 12, 21), date(2027, 3, 19)),
    ("spring", "Spring 2027", date(2027, 3, 20), date(2027, 6, 20)),
    ("summer", "Summer 2027", date(2027, 6, 21), date(2027, 9, 22)),
    ("autumn", "Autumn 2027", date(2027, 9, 23), date(2027, 12, 20)),
    ("winter", "Winter 2027", date(2027, 12, 21), date(2027, 12, 31)),
)
_HOLIDAY_THEMES = ("city", "beach", "family", "romantic")
_PROMOTIONS = (
    (
        "DEMO10",
        "Ten percent off a fictional catalog booking",
        "PERCENTAGE",
        "10.00",
        True,
        500,
    ),
    ("CITY15", "Fifteen percent off a city break", "PERCENTAGE", "15.00", True, 250),
    ("FLY20", "Twenty units off a fictional flight", "FIXED", "20.00", True, 100),
    ("STAY12", "Twelve percent off a hotel stay", "PERCENTAGE", "12.00", True, 300),
    (
        "HOLIDAY8",
        "Eight percent off a holiday package",
        "PERCENTAGE",
        "8.00",
        True,
        400,
    ),
    ("WEEKEND25", "Twenty-five units off a weekend trip", "FIXED", "25.00", True, 150),
    ("FAMILY5", "Five percent off a family trip", "PERCENTAGE", "5.00", True, 200),
    (
        "EXPLORE30",
        "Thirty units off an exploration package",
        "FIXED",
        "30.00",
        True,
        80,
    ),
    (
        "PAUSED10",
        "A currently paused fictional promotion",
        "PERCENTAGE",
        "10.00",
        False,
        500,
    ),
    (
        "SOLDOUT",
        "A fictional promotion with no remaining uses",
        "FIXED",
        "15.00",
        True,
        0,
    ),
)


def _seed_id(entity: str, key: str) -> UUID:
    """Return a stable UUID so reruns merge the same seed records."""
    return uuid5(NAMESPACE_URL, f"travel-catalog-seed:{entity}:{key}")


def seed_catalog(session: Session) -> dict[str, int]:
    """Idempotently upsert the complete fictional demo catalog."""
    airport_ids: dict[str, UUID] = {}
    for code, name, city, country, timezone in _AIRPORTS:
        airport_id = _seed_id("airport", code)
        airport_ids[code] = airport_id
        _ = session.merge(
            Airport(
                id=airport_id,
                code=code,
                name=name,
                city=city,
                country=country,
                timezone=timezone,
            )
        )

    airline_ids: dict[str, UUID] = {}
    for code, name in _AIRLINES:
        airline_id = _seed_id("airline", code)
        airline_ids[code] = airline_id
        _ = session.merge(Airline(id=airline_id, code=code, name=name))
    session.flush()

    flight_count = 0
    flight_base_date = date(2027, 6, 1)
    for route_index, (origin, destination, base_duration, base_price) in enumerate(
        _ROUTES
    ):
        for date_index, day_offset in enumerate((0, 7, 21)):
            flight_date = flight_base_date + timedelta(days=day_offset)
            for cabin_index, cabin_class in enumerate(_CABIN_CLASSES):
                airline_code, _ = _AIRLINES[
                    (route_index + date_index + cabin_index) % len(_AIRLINES)
                ]
                flight_number = (
                    f"{210 + route_index * 20 + date_index * 3 + cabin_index:03d}"
                )
                departure = datetime.combine(
                    flight_date,
                    time(hour=7 + ((route_index + date_index) % 12)),
                    tzinfo=UTC,
                )
                duration = base_duration + date_index * 15
                arrival = departure + timedelta(minutes=duration)
                multiplier = (Decimal("1.00"), Decimal("1.45"), Decimal("2.70"))[
                    cabin_index
                ]
                price = (base_price * multiplier + Decimal(date_index * 12)).quantize(
                    Decimal("0.01")
                )
                seats = (
                    18
                    if route_index >= len(_ROUTES) - 2
                    else (18, 4, 0)[(route_index + date_index + cabin_index) % 3]
                )
                key = ":".join(
                    (airline_code, flight_number, departure.isoformat(), cabin_class)
                )
                _ = session.merge(
                    Flight(
                        id=_seed_id("flight", key),
                        airline_id=airline_ids[airline_code],
                        flight_number=f"{airline_code}{flight_number}",
                        origin_airport_id=airport_ids[origin],
                        destination_airport_id=airport_ids[destination],
                        departure_time=departure,
                        arrival_time=arrival,
                        duration_minutes=duration,
                        stops=(route_index + date_index) % 2,
                        cabin_class=cabin_class,
                        available_seats=seats,
                        price=price,
                        currency="USD",
                    )
                )
                flight_count += 1
    session.flush()

    amenity_count = 0
    room_count = 0
    for hotel_index in range(15):
        city, country, latitude, longitude, currency = _HOTEL_CITIES[
            hotel_index % len(_HOTEL_CITIES)
        ]
        hotel_id = _seed_id("hotel", str(hotel_index + 1))
        hotel_number = hotel_index + 1
        hotel_style = ("Harbor", "Garden", "Central")[hotel_index % 3]
        hotel = Hotel(
            id=hotel_id,
            name=f"{city} {hotel_style} Demo Hotel {hotel_number:02d}",
            city=city,
            country=country,
            address=f"{hotel_number} Fictional Avenue, {city}",
            latitude=latitude + Decimal(hotel_index % 3) / Decimal("100"),
            longitude=longitude + Decimal(hotel_index % 4) / Decimal("100"),
            star_rating=Decimal(3 + hotel_index % 3),
            guest_rating=Decimal("3.7") + Decimal(hotel_index % 13) / Decimal("10"),
            description=f"A fictional, centrally located demo hotel in {city}.",
        )
        _ = session.merge(hotel)
        hotel_amenities = {
            _AMENITIES[hotel_index % len(_AMENITIES)],
            _AMENITIES[(hotel_index + 1) % len(_AMENITIES)],
            _AMENITIES[(hotel_index + 3) % len(_AMENITIES)],
        }
        for amenity in sorted(hotel_amenities):
            _ = session.merge(HotelAmenity(hotel_id=hotel_id, amenity=amenity))
            amenity_count += 1

        for room_index, room_type in enumerate(("Standard King", "Family Suite")):
            room_key = f"{hotel_number}:{room_type}"
            _ = session.merge(
                Room(
                    id=_seed_id("room", room_key),
                    hotel_id=hotel_id,
                    room_type=room_type,
                    capacity=2 if room_index == 0 else 4,
                    nightly_price=Decimal(100 + hotel_index * 13 + room_index * 65),
                    currency=currency,
                    refundable=(hotel_index + room_index) % 2 == 0,
                    available_rooms=0 if hotel_index == 14 else 2 + hotel_index % 5,
                )
            )
            room_count += 1
    for (
        city,
        country,
        latitude,
        longitude,
        name,
        description,
        amenities,
        nightly_price,
    ) in _INSPIRED_TEST_HOTELS:
        hotel_id = _seed_id("hotel", f"inspired-test:{city}")
        _ = session.merge(
            Hotel(
                id=hotel_id,
                name=name,
                city=city,
                country=country,
                address=f"1 Fictional Test Lane, {city}",
                latitude=latitude,
                longitude=longitude,
                star_rating=Decimal("4.0"),
                guest_rating=Decimal("4.6"),
                description=description,
            )
        )
        for amenity in amenities:
            _ = session.merge(HotelAmenity(hotel_id=hotel_id, amenity=amenity))
            amenity_count += 1
        room_type = "Demo Double Room"
        _ = session.merge(
            Room(
                id=_seed_id("room", f"inspired-test:{city}:{room_type}"),
                hotel_id=hotel_id,
                room_type=room_type,
                capacity=2,
                nightly_price=nightly_price,
                currency="USD",
                refundable=True,
                available_rooms=8,
            )
        )
        room_count += 1
    session.flush()

    package_destinations = tuple(city for city, *_ in _HOTEL_CITIES)
    package_types = ("CULTURAL", "BEACH", "ADVENTURE", "FAMILY")
    for package_index in range(20):
        destination = package_destinations[package_index % len(package_destinations)]
        package_type = package_types[package_index % len(package_types)]
        season, display_period, available_from, available_until = _HOLIDAY_SEASONS[
            package_index % len(_HOLIDAY_SEASONS)
        ]
        theme = _HOLIDAY_THEMES[package_index % len(_HOLIDAY_THEMES)]
        package_name = (
            f"{destination} {package_type.title()} Escape {package_index + 1:02d}"
        )
        package_description = (
            f"A fictional {package_type.lower()} itinerary in {destination}."
        )
        _ = session.merge(
            HolidayPackage(
                id=_seed_id("holiday", f"package-{package_index + 1:02d}"),
                name=package_name,
                destination=destination,
                description=package_description,
                duration_days=3 + package_index % 10,
                price=Decimal(450 + package_index * 115),
                currency=_HOTEL_CITIES[package_index % len(_HOTEL_CITIES)][4],
                rating=Decimal("3.5") + Decimal(package_index % 15) / Decimal("10"),
                package_type=package_type,
                included_items=[
                    "Accommodation",
                    "Local orientation tour",
                    f"Fictional {package_type.lower()} activity",
                ],
                available_from=available_from,
                available_until=available_until,
                is_featured=package_index < 8,
                display_period=display_period,
                flexible_dates=package_index % 5 != 0,
                season_tags=f"{season},{theme}",
                popularity_score=100 - package_index * 3,
            )
        )
    for package_index, (
        destination,
        name,
        description,
        duration_days,
        price,
        package_type,
        included_items,
        rating,
    ) in enumerate(
        (
            (
                "Kyoto",
                "Kyoto Lantern Trails Demo Escape",
                "A fictional culture-focused Kyoto itinerary for testing a "
                "complete holiday booking.",
                7,
                Decimal("1180.00"),
                "CULTURAL",
                [
                    "Demo accommodation",
                    "Temple district walk",
                    "Fictional tea workshop",
                ],
                Decimal("4.8"),
            ),
            (
                "Lisbon",
                "Lisbon Courtyard Discovery Demo Escape",
                "A fictional Lisbon city break for testing a complete holiday booking.",
                6,
                Decimal("940.00"),
                "CITY",
                ["Demo accommodation", "Old town orientation", "Fictional food tour"],
                Decimal("4.7"),
            ),
        ),
        start=1,
    ):
        _ = session.merge(
            HolidayPackage(
                id=_seed_id("holiday", f"inspired-test:{destination}"),
                name=name,
                destination=destination,
                description=description,
                duration_days=duration_days,
                price=price,
                currency="USD",
                rating=rating,
                package_type=package_type,
                included_items=included_items,
                available_from=date(2026, 10, 1),
                available_until=date(2027, 12, 31),
                is_featured=False,
                display_period="Demo dates",
                flexible_dates=True,
                season_tags="spring,summer,autumn,winter,city,cultural",
                popularity_score=40 - package_index,
            )
        )

    valid_from = datetime(2025, 1, 1, tzinfo=UTC)
    valid_until = datetime(2035, 12, 31, 23, 59, tzinfo=UTC)
    for code, description, discount_type, value, active, usage_limit in _PROMOTIONS:
        _ = session.merge(
            Promotion(
                id=_seed_id("promotion", code),
                code=code,
                description=description,
                discount_type=discount_type,
                discount_value=Decimal(value),
                valid_from=valid_from,
                valid_until=valid_until,
                usage_limit=usage_limit,
                active=active,
            )
        )

    session.commit()
    return {
        "airports": len(_AIRPORTS),
        "airlines": len(_AIRLINES),
        "flights": flight_count,
        "hotels": 15 + len(_INSPIRED_TEST_HOTELS),
        "hotel_amenities": amenity_count,
        "rooms": room_count,
        "holiday_packages": 22,
        "promotions": len(_PROMOTIONS),
    }


def main() -> int:
    """Seed the configured database from the current service directory."""
    with get_session_factory()() as session:
        counts = seed_catalog(session)
    invalidated = invalidate_groq_holiday_cache(settings.redis_url)
    summary = ", ".join(f"{name}={count}" for name, count in counts.items())
    print(
        f"Catalog demo data is ready ({summary}); "
        f"cleared {invalidated} Groq cache entries."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
