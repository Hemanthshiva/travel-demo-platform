"""Deterministic Booking domain and HTTP lifecycle tests."""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Column, Table, Uuid, create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.booking_service.app.api.dependencies import get_current_user_id
from services.booking_service.app.clients.catalog import CatalogBookingItem
from services.booking_service.app.clients.payment import PaymentResult
from services.booking_service.app.core.errors import BookingError, DependencyUnavailable
from services.booking_service.app.core.state_machine import transition_booking
from services.booking_service.app.db.models import (
    Base,
    Booking,
    BookingItemType,
    BookingOperation,
    BookingQuote,
    BookingStatus,
    BookingType,
    OperationStatus,
    Traveller,
    TravellerType,
    utc_now,
)
from services.booking_service.app.db.session import get_session
from services.booking_service.app.main import app
from services.booking_service.app.repositories.booking_repo import list_bookings
from services.booking_service.app.schemas.booking import (
    CreateBookingRequest,
    PaymentSelection,
    QuoteItemInput,
    QuoteRequest,
    TravellerInput,
)
from services.booking_service.app.services.booking_orchestrator import (
    create_booking,
    retry_booking_payment,
    update_booking,
)
from services.booking_service.app.services.cancellation_service import cancel_booking
from services.booking_service.app.services.quote_service import create_quote

USER_ID = UUID("00000000-0000-0000-0000-000000000001")
OTHER_USER_ID = UUID("00000000-0000-0000-0000-000000000002")
TRAVEL_DATE = date.today() + timedelta(days=60)
FLIGHT_ID = UUID("00000000-0000-0000-0000-000000000010")

# Booking references Auth's user table but deliberately does not map it.
_ = Table("users", Base.metadata, Column("id", Uuid(as_uuid=True), primary_key=True))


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


def quote_snapshot() -> dict[str, object]:
    return {
        "item_type": "FLIGHT",
        "source_item_id": str(FLIGHT_ID),
        "display_name": "Demo Airways: LHR to BCN",
        "quantity": 1,
        "unit_price": "100.00",
        "total_price": "100.00",
        "currency": "GBP",
        "start_date": TRAVEL_DATE.isoformat(),
        "end_date": TRAVEL_DATE.isoformat(),
        "item_snapshot": {"flight_number": "DA100"},
    }


def traveller() -> TravellerInput:
    return TravellerInput(
        first_name="Jane", last_name="Doe", traveller_type=TravellerType.ADULT
    )


def add_quote(
    session: Session, user_id: UUID = USER_ID, *, total: Decimal = Decimal("100.00")
) -> BookingQuote:
    person = traveller()
    snapshot = quote_snapshot()
    snapshot["unit_price"] = str(total)
    snapshot["total_price"] = str(total)
    quote = BookingQuote(
        user_id=user_id,
        booking_type=BookingType.FLIGHT,
        currency="GBP",
        subtotal=total,
        discount=Decimal("0.00"),
        total=total,
        start_date=TRAVEL_DATE,
        end_date=TRAVEL_DATE,
        item_snapshots=[snapshot],
        traveller_snapshots=[person.model_dump(mode="json")],
        expires_at=utc_now() + timedelta(minutes=15),
    )
    session.add(quote)
    session.commit()
    session.refresh(quote)
    return quote


class FakeCatalog:
    def __init__(self, price: Decimal = Decimal("100.00")) -> None:
        self.price = price
        self.reservations: list[tuple[UUID, str]] = []
        self.confirmations: list[UUID] = []
        self.releases: list[UUID] = []
        self.fail_confirm = False
        self.fail_reserve = False
        self.reserve_calls = 0
        self.validation_calls = 0

    async def validate_item(
        self,
        *,
        item_type: BookingItemType,
        item_id: UUID,
        quantity: int,
        start_date: date | None,
        end_date: date | None,
        guests: int,
        correlation_id: str,
    ) -> CatalogBookingItem:
        self.validation_calls += 1
        return CatalogBookingItem(
            item_type=item_type,
            source_item_id=item_id,
            display_name="Demo Airways: LHR to BCN",
            unit_price=self.price,
            currency="GBP",
            total_price=self.price,
            start_date=TRAVEL_DATE,
            end_date=TRAVEL_DATE,
            item_snapshot={"flight_number": "DA100"},
        )

    async def reserve_inventory(
        self,
        *,
        booking_id: UUID,
        items: list[dict[str, object]],
        idempotency_key: str,
        correlation_id: str,
    ) -> None:
        self.reserve_calls += 1
        if self.fail_reserve:
            raise DependencyUnavailable
        self.reservations.append((booking_id, idempotency_key))

    async def confirm_reservation(
        self, *, booking_id: UUID, idempotency_key: str, correlation_id: str
    ) -> None:
        if self.fail_confirm:
            raise DependencyUnavailable
        self.confirmations.append(booking_id)

    async def release_reservation(
        self, *, booking_id: UUID, idempotency_key: str, correlation_id: str
    ) -> None:
        self.releases.append(booking_id)


class FakePayment:
    def __init__(self, *, failure: str | None = None) -> None:
        self.failure = failure
        self.authorizations = 0
        self.refunds: list[UUID] = []

    async def authorize(
        self,
        *,
        booking_id: UUID,
        user_id: UUID,
        total_amount: str,
        currency: str,
        payment: PaymentSelection,
        access_token: str,
        idempotency_key: str,
        correlation_id: str,
    ) -> PaymentResult:
        self.authorizations += 1
        if self.failure:
            raise BookingError(self.failure, "Mock payment failed.", 402)
        return PaymentResult(
            transaction_id=uuid4(),
            reference="MOCK-TEST",
            status="CAPTURED",
            amount_applied=Decimal(total_amount),
            payment_method=payment.method,
            created_at=utc_now(),
            booking_id=booking_id,
            currency=currency,
        )

    async def refund(
        self,
        *,
        transaction_id: UUID,
        access_token: str,
        idempotency_key: str,
        correlation_id: str,
    ) -> PaymentResult:
        self.refunds.append(transaction_id)
        return PaymentResult(
            transaction_id=transaction_id,
            reference="MOCK-TEST-REFUND",
            status="REFUNDED",
            amount_applied=Decimal("100.00"),
            payment_method="MOCK_CARD",
            created_at=utc_now(),
            booking_id=uuid4(),
            currency="GBP",
        )


def create_request(quote: BookingQuote) -> CreateBookingRequest:
    return CreateBookingRequest(
        quote_id=quote.id,
        payment=PaymentSelection(
            method="MOCK_CARD", mock_payment_token="mock_success_token"
        ),
    )


@pytest.mark.asyncio
async def test_quote_uses_catalog_prices_and_persists_owner(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    request = QuoteRequest(
        booking_type=BookingType.FLIGHT,
        items=[
            QuoteItemInput(
                item_type=BookingItemType.FLIGHT, source_item_id=FLIGHT_ID, quantity=1
            )
        ],
        travellers=[traveller()],
        start_date=TRAVEL_DATE,
    )
    with db_factory() as session:
        result = await create_quote(session, USER_ID, request, catalog, "correlation")
        stored = session.get(BookingQuote, result.quote_id)
        assert stored is not None
        assert stored.user_id == USER_ID
        assert result.total_amount == Decimal("100.00")
        assert result.items_snapshot[0]["source_item_id"] == str(FLIGHT_ID)


@pytest.mark.asyncio
async def test_ai_holiday_demo_package_quotes_and_books_without_catalog_inventory(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment()
    ai_id = f"ai_{uuid4().hex}"
    end_date = TRAVEL_DATE + timedelta(days=6)
    snapshot = {
        "type": "HOLIDAY",
        "id": ai_id,
        "name": "Kyoto Garden Escape",
        "destination": "Kyoto",
        "description": "A fictional week among gardens.",
        "duration_days": 6,
        "price": "1850.00",
        "currency": "GBP",
        "rating": 4.6,
        "package_type": "Cultural",
        "included_items": ["Hotel", "Breakfast", "Local transfers"],
        "available_from": date.today().isoformat(),
        "available_to": (date.today() + timedelta(days=300)).isoformat(),
        "start_date": TRAVEL_DATE.isoformat(),
        "end_date": end_date.isoformat(),
        "is_demo": True,
    }
    request = QuoteRequest(
        booking_type=BookingType.HOLIDAY,
        items=[
            QuoteItemInput(
                item_type=BookingItemType.PACKAGE,
                source_item_id=ai_id,
                quantity=1,
                item_snapshot=snapshot,
            )
        ],
        travellers=[traveller()],
        start_date=TRAVEL_DATE,
        end_date=end_date,
    )

    with db_factory() as session:
        quote_response = await create_quote(
            session, USER_ID, request, catalog, "demo-package-quote"
        )
        quote = session.get(BookingQuote, quote_response.quote_id)
        assert quote is not None
        assert quote_response.total_amount == Decimal("1850.00")
        assert quote.item_snapshots[0]["item_snapshot"] == snapshot
        assert catalog.validation_calls == 0

        booking, replayed = await create_booking(
            session,
            user_id=USER_ID,
            request=create_request(quote),
            idempotency_key="demo-package-booking",
            access_token="test-token",
            correlation_id="demo-package",
            catalog=catalog,
            payment=payment,
        )
        assert replayed is False
        assert booking.status == BookingStatus.CONFIRMED
        assert booking.booking_reference.startswith("DEMO-AI-")
        assert len(booking.booking_reference) == 18
        assert booking.items[0].source_item_id == UUID(ai_id[3:])
        assert booking.items[0].item_snapshot["item_snapshot"] == snapshot
        assert booking.items[0].item_snapshot["display_name"] == snapshot["name"]
        assert Decimal(str(booking.items[0].item_snapshot["unit_price"])) == Decimal(
            str(snapshot["price"])
        )
        assert catalog.reserve_calls == 0
        assert catalog.validation_calls == 0
        assert catalog.confirmations == []
        assert payment.authorizations == 1

        cancelled, replayed = await cancel_booking(
            session,
            booking_id=booking.id,
            user_id=USER_ID,
            reason="Demo cleanup",
            idempotency_key="demo-package-cancel",
            access_token="test-token",
            correlation_id="demo-package",
            catalog=catalog,
            payment=payment,
        )
        assert replayed is False
        assert cancelled.status == BookingStatus.CANCELLED
        assert len(payment.refunds) == 1
        assert payment.refunds[0] == booking.payment_transaction_id
        assert catalog.releases == []
        assert booking.items[0].item_snapshot["item_snapshot"] == snapshot


@pytest.mark.asyncio
async def test_ai_holiday_demo_requires_a_truthful_package_snapshot() -> None:
    catalog = FakeCatalog()
    ai_id = f"ai_{uuid4().hex}"
    with pytest.raises(ValueError, match="matching demo item snapshot"):
        QuoteItemInput(
            item_type=BookingItemType.PACKAGE,
            source_item_id=ai_id,
            quantity=1,
            item_snapshot={
                "type": "HOLIDAY",
                "id": ai_id,
                "is_demo": False,
            },
        )
    assert catalog.validation_calls == 0


@pytest.mark.asyncio
async def test_ai_flight_demo_quotes_books_and_cancels_without_catalog(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment()
    ai_id = f"ai_{uuid4().hex}"
    departure = datetime.combine(
        TRAVEL_DATE, datetime.min.time(), tzinfo=UTC
    ) + timedelta(hours=8)
    arrival = departure + timedelta(hours=7)
    snapshot = {
        "type": "FLIGHT",
        "id": ai_id,
        "flight_number": "DEMO-01",
        "airline_code": "AI",
        "airline_name": "Fictional Demo Air",
        "origin": {
            "code": "LHR",
            "name": "London Heathrow",
            "city": "London",
            "country": "United Kingdom",
            "timezone": "Europe/London",
        },
        "destination": {
            "code": "JFK",
            "name": "New York Atlantic",
            "city": "New York",
            "country": "United States",
            "timezone": "America/New_York",
        },
        "departure_time": departure.isoformat().replace("+00:00", "Z"),
        "arrival_time": arrival.isoformat().replace("+00:00", "Z"),
        "duration_minutes": 420,
        "stops": 1,
        "cabin_class": "ECONOMY",
        "price": "640.00",
        "currency": "GBP",
        "is_demo": True,
    }
    request = QuoteRequest(
        booking_type=BookingType.FLIGHT,
        items=[
            QuoteItemInput(
                item_type=BookingItemType.FLIGHT,
                source_item_id=ai_id,
                quantity=1,
                item_snapshot=snapshot,
            )
        ],
        travellers=[traveller()],
        start_date=TRAVEL_DATE,
    )

    with db_factory() as session:
        quote_response = await create_quote(
            session, USER_ID, request, catalog, "demo-flight-quote"
        )
        quote = session.get(BookingQuote, quote_response.quote_id)
        assert quote is not None
        assert quote_response.total_amount == Decimal("640.00")
        assert quote.item_snapshots[0]["item_snapshot"] == snapshot
        assert catalog.validation_calls == 0

        booking, _ = await create_booking(
            session,
            user_id=USER_ID,
            request=create_request(quote),
            idempotency_key="demo-flight-create",
            access_token="test-token",
            correlation_id="demo-flight",
            catalog=catalog,
            payment=payment,
        )
        assert booking.status == BookingStatus.CONFIRMED
        assert booking.booking_reference.startswith("DEMO-AI-")
        assert booking.items[0].item_snapshot["item_snapshot"] == snapshot
        assert payment.authorizations == 1
        assert catalog.validation_calls == 0
        assert catalog.reserve_calls == 0

        cancelled, _ = await cancel_booking(
            session,
            booking_id=booking.id,
            user_id=USER_ID,
            reason="Demo cleanup",
            idempotency_key="demo-flight-cancel",
            access_token="test-token",
            correlation_id="demo-flight",
            catalog=catalog,
            payment=payment,
        )
        assert cancelled.status == BookingStatus.CANCELLED
        assert payment.refunds == [booking.payment_transaction_id]
        assert catalog.releases == []
        assert booking.items[0].item_snapshot["item_snapshot"] == snapshot


@pytest.mark.asyncio
async def test_ai_hotel_demo_prices_stay_and_cancels_without_catalog(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment()
    ai_id = f"ai_{uuid4().hex}"
    end_date = TRAVEL_DATE + timedelta(days=4)
    snapshot = {
        "type": "HOTEL",
        "id": ai_id,
        "name": "Fictional Kyoto Stay",
        "city": "Kyoto",
        "country": "Japan",
        "address": "Fictional demo address",
        "description": "A fictional stay near the gardens.",
        "amenities": ["Breakfast", "Walkable location"],
        "lowest_nightly_price": "180.00",
        "currency": "GBP",
        "check_in": TRAVEL_DATE.isoformat(),
        "check_out": end_date.isoformat(),
        "is_demo": True,
    }
    request = QuoteRequest(
        booking_type=BookingType.HOTEL,
        items=[
            QuoteItemInput(
                item_type=BookingItemType.HOTEL,
                source_item_id=ai_id,
                quantity=2,
                item_snapshot=snapshot,
            )
        ],
        travellers=[traveller()],
        start_date=TRAVEL_DATE,
        end_date=end_date,
    )

    with db_factory() as session:
        quote_response = await create_quote(
            session, USER_ID, request, catalog, "demo-hotel-quote"
        )
        quote = session.get(BookingQuote, quote_response.quote_id)
        assert quote is not None
        assert quote_response.total_amount == Decimal("1440.00")
        assert quote.item_snapshots[0]["item_snapshot"] == snapshot
        assert quote.item_snapshots[0]["unit_price"] == 720
        assert catalog.validation_calls == 0

        booking, _ = await create_booking(
            session,
            user_id=USER_ID,
            request=create_request(quote),
            idempotency_key="demo-hotel-create",
            access_token="test-token",
            correlation_id="demo-hotel",
            catalog=catalog,
            payment=payment,
        )
        assert booking.status == BookingStatus.CONFIRMED
        assert booking.booking_reference.startswith("DEMO-AI-")
        assert booking.items[0].item_snapshot["item_snapshot"] == snapshot
        assert payment.authorizations == 1
        assert catalog.validation_calls == 0
        assert catalog.reserve_calls == 0

        cancelled, _ = await cancel_booking(
            session,
            booking_id=booking.id,
            user_id=USER_ID,
            reason="Demo cleanup",
            idempotency_key="demo-hotel-cancel",
            access_token="test-token",
            correlation_id="demo-hotel",
            catalog=catalog,
            payment=payment,
        )
        assert cancelled.status == BookingStatus.CANCELLED
        assert payment.refunds == [booking.payment_transaction_id]
        assert catalog.releases == []
        assert booking.items[0].item_snapshot["item_snapshot"] == snapshot


@pytest.mark.asyncio
async def test_create_replay_reserves_and_charges_only_once(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        request = create_request(quote)
        first, replayed = await create_booking(
            session,
            user_id=USER_ID,
            request=request,
            idempotency_key="create-once",
            access_token="test-token",
            correlation_id="test-correlation",
            catalog=catalog,
            payment=payment,
        )
        second, was_replay = await create_booking(
            session,
            user_id=USER_ID,
            request=request,
            idempotency_key="create-once",
            access_token="test-token",
            correlation_id="test-correlation",
            catalog=catalog,
            payment=payment,
        )
        assert first.id == second.id
        assert first.status == BookingStatus.CONFIRMED
        assert replayed is False and was_replay is True
        assert len(catalog.reservations) == 1
        assert payment.authorizations == 1
        assert len(catalog.confirmations) == 1


@pytest.mark.asyncio
async def test_pending_create_retry_repeats_idempotent_inventory_reservation(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    catalog.fail_reserve = True
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        request = create_request(quote)
        with pytest.raises(DependencyUnavailable):
            await create_booking(
                session,
                user_id=USER_ID,
                request=request,
                idempotency_key="pending-reservation",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        catalog.fail_reserve = False
        booking, replayed = await create_booking(
            session,
            user_id=USER_ID,
            request=request,
            idempotency_key="pending-reservation",
            access_token="token",
            correlation_id="cid",
            catalog=catalog,
            payment=payment,
        )
        assert replayed is True
        assert booking.status == BookingStatus.CONFIRMED
        assert catalog.reserve_calls == 2
        assert payment.authorizations == 1


@pytest.mark.asyncio
async def test_expired_quote_cannot_be_booked(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        quote.expires_at = utc_now() - timedelta(seconds=1)
        session.commit()
        with pytest.raises(BookingError) as error:
            await create_booking(
                session,
                user_id=USER_ID,
                request=create_request(quote),
                idempotency_key="expired-quote",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        assert error.value.code == "QUOTE_EXPIRED"
        assert catalog.reserve_calls == 0
        assert payment.authorizations == 0


@pytest.mark.asyncio
async def test_create_rejects_price_drift_before_reservation(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog(price=Decimal("125.00"))
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        with pytest.raises(
            BookingError, match="Availability or price changed"
        ) as error:
            await create_booking(
                session,
                user_id=USER_ID,
                request=create_request(quote),
                idempotency_key="drift",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        assert error.value.code == "AVAILABILITY_CHANGED"
        assert catalog.reservations == []
        assert payment.authorizations == 0


@pytest.mark.asyncio
async def test_payment_failure_marks_booking_failed_and_releases_inventory(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment(failure="PAYMENT_DECLINED")
    with db_factory() as session:
        quote = add_quote(session)
        with pytest.raises(BookingError) as error:
            await create_booking(
                session,
                user_id=USER_ID,
                request=create_request(quote),
                idempotency_key="decline",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        assert error.value.code == "PAYMENT_DECLINED"
        with pytest.raises(BookingError) as replay_error:
            await create_booking(
                session,
                user_id=USER_ID,
                request=create_request(quote),
                idempotency_key="decline",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        assert replay_error.value.code == error.value.code
        assert replay_error.value.status_code == error.value.status_code == 402
        assert payment.authorizations == 1
        booking = session.scalar(select(Booking).where(Booking.quote_id == quote.id))
        assert booking is not None and booking.status == BookingStatus.FAILED
        assert catalog.releases == [booking.id]


@pytest.mark.asyncio
async def test_pending_retry_releases_on_payment_failure_after_reserving(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    catalog.fail_confirm = True
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        with pytest.raises(BookingError):
            await create_booking(
                session,
                user_id=USER_ID,
                request=create_request(quote),
                idempotency_key="compensate",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        booking = session.scalar(select(Booking).where(Booking.quote_id == quote.id))
        operation = session.scalar(
            select(BookingOperation).where(
                BookingOperation.idempotency_key == "compensate"
            )
        )
        assert booking is not None and booking.status == BookingStatus.PENDING
        assert operation is not None and operation.status == OperationStatus.PENDING
        assert payment.refunds
        assert catalog.releases == [booking.id]


@pytest.mark.asyncio
async def test_pending_booking_can_retry_payment_with_new_selection(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    catalog.fail_confirm = True
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        with pytest.raises(BookingError):
            await create_booking(
                session,
                user_id=USER_ID,
                request=create_request(quote),
                idempotency_key="pending-create",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        booking = session.scalar(select(Booking).where(Booking.quote_id == quote.id))
        assert booking is not None and booking.status == BookingStatus.PENDING
        catalog.fail_confirm = False
        payment.failure = "PAYMENT_DECLINED"
        payment_selection = PaymentSelection(
            method="MOCK_CARD",
            mock_payment_token="mock_declined_token",
            promotional_credit_amount=Decimal("0.00"),
        )
        with pytest.raises(BookingError) as declined:
            await retry_booking_payment(
                session,
                booking_id=booking.id,
                user_id=USER_ID,
                payment_selection=payment_selection,
                idempotency_key="payment-declined",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        assert declined.value.code == "PAYMENT_DECLINED"
        assert booking.status == BookingStatus.PENDING
        payment.failure = None
        retried, replayed = await retry_booking_payment(
            session,
            booking_id=booking.id,
            user_id=USER_ID,
            payment_selection=PaymentSelection(
                method="MOCK_CARD",
                mock_payment_token="mock_success_token",
                promotional_credit_amount=Decimal("0.00"),
            ),
            idempotency_key="payment-retry-success",
            access_token="token",
            correlation_id="cid",
            catalog=catalog,
            payment=payment,
        )
        assert retried.status == BookingStatus.CONFIRMED
        assert retried.payment_transaction_id is not None
        assert replayed is False
        authorization_count = payment.authorizations
        replay, was_replay = await retry_booking_payment(
            session,
            booking_id=booking.id,
            user_id=USER_ID,
            payment_selection=PaymentSelection(
                method="MOCK_CARD",
                mock_payment_token="mock_success_token",
                promotional_credit_amount=Decimal("0.00"),
            ),
            idempotency_key="payment-retry-success",
            access_token="token",
            correlation_id="cid",
            catalog=catalog,
            payment=payment,
        )
        assert replay.id == retried.id
        assert was_replay is True
        assert payment.authorizations == authorization_count


@pytest.mark.asyncio
async def test_same_idempotency_key_with_different_payload_conflicts(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        await create_booking(
            session,
            user_id=USER_ID,
            request=create_request(quote),
            idempotency_key="same-key",
            access_token="token",
            correlation_id="cid",
            catalog=catalog,
            payment=payment,
        )
        different = create_request(quote)
        different.payment.promotional_credit_amount = Decimal("1.00")
        with pytest.raises(BookingError) as error:
            await create_booking(
                session,
                user_id=USER_ID,
                request=different,
                idempotency_key="same-key",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        assert error.value.code == "IDEMPOTENCY_CONFLICT"


@pytest.mark.asyncio
async def test_cancellation_refunds_releases_and_replays_once(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        booking, _ = await create_booking(
            session,
            user_id=USER_ID,
            request=create_request(quote),
            idempotency_key="cancel-create",
            access_token="token",
            correlation_id="cid",
            catalog=catalog,
            payment=payment,
        )
        booking.cancellation_deadline = utc_now() + timedelta(days=1)
        session.commit()
        cancelled, replayed = await cancel_booking(
            session,
            booking_id=booking.id,
            user_id=USER_ID,
            reason="Plans changed",
            idempotency_key="cancel-once",
            access_token="token",
            correlation_id="cid",
            catalog=catalog,
            payment=payment,
        )
        replay, was_replay = await cancel_booking(
            session,
            booking_id=booking.id,
            user_id=USER_ID,
            reason="Plans changed",
            idempotency_key="cancel-once",
            access_token="token",
            correlation_id="cid",
            catalog=catalog,
            payment=payment,
        )
        assert cancelled.status == replay.status == BookingStatus.CANCELLED
        assert replayed is False and was_replay is True
        assert len(payment.refunds) == 1
        assert len(catalog.releases) == 1


@pytest.mark.asyncio
async def test_pending_booking_can_be_cancelled_without_payment_refund(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    catalog.fail_confirm = True
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        with pytest.raises(BookingError):
            await create_booking(
                session,
                user_id=USER_ID,
                request=create_request(quote),
                idempotency_key="pending-cancel-create",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )
        booking = session.scalar(select(Booking).where(Booking.quote_id == quote.id))
        assert booking is not None and booking.status == BookingStatus.PENDING
        refunds_before_cancel = len(payment.refunds)
        cancelled, replayed = await cancel_booking(
            session,
            booking_id=booking.id,
            user_id=USER_ID,
            reason="Payment not completed",
            idempotency_key="pending-cancel",
            access_token="token",
            correlation_id="cid",
            catalog=catalog,
            payment=payment,
        )
        assert cancelled.status == BookingStatus.CANCELLED
        assert replayed is False
        assert len(payment.refunds) == refunds_before_cancel
        assert catalog.releases[-1] == booking.id


def test_state_machine_rejects_terminal_state_changes() -> None:
    booking = Booking(
        quote_id=uuid4(),
        booking_reference="ABCDEFGHIJ",
        user_id=USER_ID,
        booking_type=BookingType.FLIGHT,
        status=BookingStatus.CANCELLED,
        start_date=TRAVEL_DATE,
        total_amount=Decimal("0.00"),
        promotional_credit_amount=Decimal("0.00"),
        payment_amount=Decimal("0.00"),
        currency="GBP",
        cancellation_deadline=datetime.now(UTC),
    )
    with pytest.raises(BookingError) as error:
        transition_booking(booking, BookingStatus.CONFIRMED)
    assert error.value.code == "INVALID_STATE_TRANSITION"


def test_past_booking_cannot_be_edited_even_if_deadline_is_future(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        quote = add_quote(session)
        booking = Booking(
            quote_id=quote.id,
            booking_reference="PASTEDIT01",
            user_id=USER_ID,
            booking_type=BookingType.FLIGHT,
            status=BookingStatus.CONFIRMED,
            start_date=date.today() - timedelta(days=1),
            end_date=date.today() - timedelta(days=1),
            total_amount=Decimal("100.00"),
            promotional_credit_amount=Decimal("0.00"),
            payment_amount=Decimal("100.00"),
            currency="GBP",
            cancellation_deadline=datetime.now(UTC) + timedelta(days=1),
        )
        booking.travellers = [
            Traveller(
                first_name="Jane",
                last_name="Doe",
                traveller_type=TravellerType.ADULT,
            )
        ]
        session.add(booking)
        session.commit()

        with pytest.raises(BookingError) as error:
            update_booking(
                session,
                booking_id=booking.id,
                user_id=USER_ID,
                travellers=[traveller()],
                contact_email=None,
                update_contact_email=False,
            )

    assert error.value.code == "TRAVEL_DATE_PASSED"


@pytest.mark.asyncio
async def test_past_booking_cannot_be_cancelled_even_if_deadline_is_future(
    db_factory: sessionmaker[Session],
) -> None:
    catalog = FakeCatalog()
    payment = FakePayment()
    with db_factory() as session:
        quote = add_quote(session)
        booking = Booking(
            quote_id=quote.id,
            booking_reference="PASTCANCEL1",
            user_id=USER_ID,
            booking_type=BookingType.FLIGHT,
            status=BookingStatus.CONFIRMED,
            start_date=date.today() - timedelta(days=1),
            end_date=date.today() - timedelta(days=1),
            total_amount=Decimal("100.00"),
            promotional_credit_amount=Decimal("0.00"),
            payment_amount=Decimal("100.00"),
            currency="GBP",
            cancellation_deadline=datetime.now(UTC) + timedelta(days=1),
        )
        session.add(booking)
        session.commit()

        with pytest.raises(BookingError) as error:
            await cancel_booking(
                session,
                booking_id=booking.id,
                user_id=USER_ID,
                reason="Too late",
                idempotency_key="past-date-cancel",
                access_token="token",
                correlation_id="cid",
                catalog=catalog,
                payment=payment,
            )

    assert error.value.code == "TRAVEL_DATE_PASSED"
    assert payment.refunds == []
    assert catalog.releases == []


def test_repository_filters_by_owner_and_paginates(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        for user_id, reference in (
            (USER_ID, "BOOKING001"),
            (USER_ID, "BOOKING002"),
            (OTHER_USER_ID, "BOOKING003"),
        ):
            quote = add_quote(session, user_id=user_id)
            session.add(
                Booking(
                    quote_id=quote.id,
                    booking_reference=reference,
                    user_id=user_id,
                    booking_type=BookingType.FLIGHT,
                    status=BookingStatus.CONFIRMED,
                    start_date=TRAVEL_DATE,
                    end_date=TRAVEL_DATE,
                    total_amount=Decimal("100.00"),
                    promotional_credit_amount=Decimal("0.00"),
                    payment_amount=Decimal("100.00"),
                    currency="GBP",
                    cancellation_deadline=datetime.now(UTC) + timedelta(days=60),
                )
            )
        session.commit()
        rows, total = list_bookings(
            session,
            USER_ID,
            status=BookingStatus.CONFIRMED,
            booking_type=BookingType.FLIGHT,
            from_date=None,
            to_date=None,
            page=1,
            page_size=1,
        )
        assert total == 2
        assert len(rows) == 1
        assert rows[0].user_id == USER_ID


@pytest.mark.asyncio
async def test_get_booking_returns_403_for_another_owner(
    db_factory: sessionmaker[Session],
) -> None:
    with db_factory() as session:
        quote = add_quote(session)
        booking = Booking(
            quote_id=quote.id,
            booking_reference="OWNERSHIP1",
            user_id=OTHER_USER_ID,
            booking_type=BookingType.FLIGHT,
            status=BookingStatus.CONFIRMED,
            start_date=TRAVEL_DATE,
            end_date=TRAVEL_DATE,
            total_amount=Decimal("100.00"),
            promotional_credit_amount=Decimal("0.00"),
            payment_amount=Decimal("100.00"),
            currency="GBP",
            cancellation_deadline=datetime.now(UTC) + timedelta(days=60),
        )
        session.add(booking)
        session.commit()
        booking_id = booking.id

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
            response = await client.get(f"/api/v1/bookings/{booking_id}")
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "ACCESS_DENIED"
    finally:
        app.dependency_overrides.clear()
