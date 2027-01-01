"""Authenticated chat assistant tests for booking ownership and intents."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import NotRequired, TypedDict
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Column, Table, Uuid, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.booking_service.app.api.dependencies import get_current_user_id
from services.booking_service.app.db.models import (
    Base,
    Booking,
    BookingQuote,
    BookingStatus,
    BookingType,
)
from services.booking_service.app.db.session import get_session
from services.booking_service.app.main import app

USER_ID = UUID("00000000-0000-0000-0000-000000000001")
OTHER_USER_ID = UUID("00000000-0000-0000-0000-000000000002")
TRAVEL_DATE = date.today() + timedelta(days=60)


class ChatBody(TypedDict):
    reply: str
    bookings: NotRequired[list[dict[str, object]] | None]


# Booking references Auth's users table without mapping it in this service.
if "users" not in Base.metadata.tables:
    Table("users", Base.metadata, Column("id", Uuid(as_uuid=True), primary_key=True))


@pytest.fixture
def db_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        engine.dispose()


def add_booking(
    session: Session,
    *,
    reference: str,
    owner_id: UUID = USER_ID,
    status: BookingStatus = BookingStatus.CONFIRMED,
    travel_date: date = TRAVEL_DATE,
) -> Booking:
    quote = BookingQuote(
        user_id=owner_id,
        booking_type=BookingType.FLIGHT,
        currency="GBP",
        subtotal=Decimal("100.00"),
        discount=Decimal("0.00"),
        total=Decimal("100.00"),
        start_date=travel_date,
        end_date=travel_date,
        item_snapshots=[],
        traveller_snapshots=[],
        expires_at=datetime.now(UTC) + timedelta(minutes=15),
    )
    session.add(quote)
    session.flush()
    booking = Booking(
        quote_id=quote.id,
        booking_reference=reference,
        user_id=owner_id,
        booking_type=BookingType.FLIGHT,
        status=status,
        start_date=travel_date,
        end_date=travel_date,
        total_amount=Decimal("100.00"),
        promotional_credit_amount=Decimal("0.00"),
        payment_amount=Decimal("100.00"),
        currency="GBP",
        cancellation_deadline=datetime.now(UTC) + timedelta(days=60),
    )
    session.add(booking)
    session.commit()
    return booking


async def send_message(
    db_factory: sessionmaker[Session], message: str
) -> tuple[int, ChatBody]:
    def override_user_id() -> UUID:
        return USER_ID

    def override_session() -> Iterator[Session]:
        with db_factory() as session:
            yield session

    app.dependency_overrides[get_current_user_id] = override_user_id
    app.dependency_overrides[get_session] = override_session
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            response = await client.post("/api/v1/chat", json={"message": message})
        return response.status_code, response.json()
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_chat_lists_only_the_current_users_bookings(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        add_booking(session, reference="MYBOOKING1")
        add_booking(session, reference="OTHERBOOK1", owner_id=OTHER_USER_ID)

    status_code, body = await send_message(db_factory, "list my bookings")

    assert status_code == 200
    assert body["reply"] == "I found one booking. Here it is."
    bookings = body.get("bookings")
    assert isinstance(bookings, list)
    assert [booking["booking_reference"] for booking in bookings] == ["MYBOOKING1"]


@pytest.mark.asyncio
async def test_chat_returns_the_next_upcoming_booking_for_singular_request(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        add_booking(
            session,
            reference="NEAREST001",
            travel_date=date.today() + timedelta(days=5),
        )
        add_booking(
            session,
            reference="OTHERBOOK1",
            owner_id=OTHER_USER_ID,
            travel_date=date.today() + timedelta(days=1),
        )
        add_booking(
            session,
            reference="LATERBOOK1",
            travel_date=date.today() + timedelta(days=30),
        )
        add_booking(
            session,
            reference="PASTBOOK01",
            travel_date=date.today() - timedelta(days=1),
        )
        add_booking(
            session,
            reference="CANCELLED1",
            status=BookingStatus.CANCELLED,
            travel_date=date.today() + timedelta(days=2),
        )

    status_code, body = await send_message(
        db_factory, "can you get my upcoming booking"
    )

    assert status_code == 200
    assert body["reply"].startswith("Your next booking is NEAREST001")
    bookings = body.get("bookings")
    assert isinstance(bookings, list)
    assert [booking["booking_reference"] for booking in bookings] == ["NEAREST001"]


@pytest.mark.asyncio
async def test_chat_lists_all_upcoming_bookings_in_travel_date_order(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        add_booking(
            session,
            reference="LATERBOOK1",
            travel_date=date.today() + timedelta(days=30),
        )
        add_booking(
            session,
            reference="SOONBOOK01",
            status=BookingStatus.PENDING,
            travel_date=date.today() + timedelta(days=5),
        )
        add_booking(
            session,
            reference="FAILED0001",
            status=BookingStatus.FAILED,
            travel_date=date.today() + timedelta(days=2),
        )

    status_code, body = await send_message(db_factory, "show my upcoming bookings")

    assert status_code == 200
    assert body["reply"] == "I found 2 upcoming bookings, ordered by travel date."
    bookings = body.get("bookings")
    assert isinstance(bookings, list)
    assert [booking["booking_reference"] for booking in bookings] == [
        "SOONBOOK01",
        "LATERBOOK1",
    ]


@pytest.mark.asyncio
async def test_chat_explains_when_there_are_no_upcoming_bookings(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        add_booking(
            session,
            reference="PASTBOOK01",
            travel_date=date.today() - timedelta(days=1),
        )

    status_code, body = await send_message(db_factory, "what is my next trip")

    assert status_code == 200
    assert body["reply"] == (
        "You don't have any upcoming bookings. I can list your past bookings or "
        "look up a booking reference."
    )
    assert body["bookings"] == []


@pytest.mark.asyncio
async def test_chat_returns_details_for_owned_booking(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        add_booking(session, reference="DETAIL1234")

    status_code, body = await send_message(
        db_factory, "show details for booking detail1234"
    )

    assert status_code == 200
    assert "DETAIL1234" in body["reply"]
    bookings = body.get("bookings")
    assert isinstance(bookings, list)
    assert bookings[0]["booking_reference"] == "DETAIL1234"


@pytest.mark.asyncio
async def test_chat_does_not_reveal_another_users_booking(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        add_booking(session, reference="OTHERBOOK1", owner_id=OTHER_USER_ID)

    status_code, body = await send_message(db_factory, "show OTHERBOOK1")

    assert status_code == 200
    assert "couldn't find" in body["reply"]
    assert body.get("bookings") is None


@pytest.mark.asyncio
async def test_chat_handles_empty_list_and_unknown_intent(
    db_factory: sessionmaker[Session],
) -> None:
    status_code, body = await send_message(db_factory, "my bookings")
    assert status_code == 200
    assert body["bookings"] == []

    status_code, body = await send_message(db_factory, "hello there")
    assert status_code == 200
    assert "my bookings" in body["reply"]


@pytest.mark.asyncio
async def test_chat_requires_authentication() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.post("/api/v1/chat", json={"message": "my bookings"})

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_chat_rejects_blank_and_oversized_messages(
    db_factory: sessionmaker[Session],
) -> None:
    def override_user_id() -> UUID:
        return USER_ID

    app.dependency_overrides[get_current_user_id] = override_user_id
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            blank = await client.post("/api/v1/chat", json={"message": "   "})
            oversized = await client.post("/api/v1/chat", json={"message": "x" * 501})
        assert blank.status_code == 422
        assert oversized.status_code == 422
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_chat_filters_bookings_by_status(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        add_booking(session, reference="CONFIRMED1", status=BookingStatus.CONFIRMED)
        add_booking(session, reference="PENDING1", status=BookingStatus.PENDING)
        add_booking(session, reference="CANCELLED1", status=BookingStatus.CANCELLED)
        add_booking(session, reference="FAILED1", status=BookingStatus.FAILED)

    status_code, body = await send_message(db_factory, "list my confirmed bookings")
    assert status_code == 200
    assert body["reply"] == "I found one booking. Here it is."
    bookings = body["bookings"]
    assert isinstance(bookings, list)
    assert [booking["booking_reference"] for booking in bookings] == ["CONFIRMED1"]

    status_code, body = await send_message(db_factory, "show pending bookings")
    assert status_code == 200
    assert body["reply"] == "I found one booking. Here it is."
    bookings = body["bookings"]
    assert isinstance(bookings, list)
    assert [booking["booking_reference"] for booking in bookings] == ["PENDING1"]

    status_code, body = await send_message(db_factory, "my cancelled bookings")
    assert status_code == 200
    assert body["reply"] == "I found one booking. Here it is."
    bookings = body["bookings"]
    assert isinstance(bookings, list)
    assert [booking["booking_reference"] for booking in bookings] == ["CANCELLED1"]

    status_code, body = await send_message(db_factory, "bookings that failed")
    assert status_code == 200
    assert body["reply"] == "I found one booking. Here it is."
    bookings = body["bookings"]
    assert isinstance(bookings, list)
    assert [booking["booking_reference"] for booking in bookings] == ["FAILED1"]


@pytest.mark.asyncio
async def test_chat_status_filter_handles_canceled_spelling(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        add_booking(session, reference="CANCELLED1", status=BookingStatus.CANCELLED)

    status_code, body = await send_message(db_factory, "list my canceled bookings")
    assert status_code == 200
    bookings = body["bookings"]
    assert isinstance(bookings, list)
    assert [booking["booking_reference"] for booking in bookings] == ["CANCELLED1"]
