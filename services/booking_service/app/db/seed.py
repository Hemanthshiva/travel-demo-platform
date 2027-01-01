"""Create deterministic demo bookings through the owned service workflows."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from sqlalchemy.orm import Session

from ..clients.catalog import CatalogClient
from ..clients.payment import PaymentClient
from ..core.config import get_settings
from ..core.errors import BookingError
from ..db.models import (
    Booking,
    BookingItemType,
    BookingStatus,
    BookingType,
    OperationStatus,
    OperationType,
    TravellerType,
)
from ..db.session import get_session_factory
from ..repositories.booking_repo import get_booking, get_operation
from ..schemas.booking import (
    CreateBookingRequest,
    PaymentSelection,
    QuoteItemInput,
    QuoteRequest,
    TravellerInput,
)
from ..services.booking_orchestrator import create_booking
from ..services.cancellation_service import cancel_booking
from ..services.quote_service import create_quote

_DEMO_EMAIL = "demo.customer@example.test"
_CUSTOMER = TravellerInput(
    first_name="Demo", last_name="Customer", traveller_type=TravellerType.ADULT
)
_FLIGHT_ID = uuid5(
    NAMESPACE_URL,
    "travel-catalog-seed:flight:NA:210:2027-06-01T07:00:00+00:00:ECONOMY",
)
_CONFIRMED_KEY = "booking-demo-seed-v1-confirmed"
_CANCELLED_KEY = "booking-demo-seed-v1-cancelled"
_CANCEL_REASON = "Idempotent demo history seed"


def _login() -> tuple[UUID, str]:
    """Obtain a demo customer's identity through Auth, never its private DB."""
    settings = get_settings()
    password = settings.demo_customer_password.get_secret_value()
    if not password:
        raise RuntimeError("Set AUTH_DEMO_CUSTOMER_PASSWORD before seeding bookings.")
    try:
        response = httpx.post(
            f"{settings.auth_base_url.rstrip('/')}/api/v1/auth/login",
            json={"email": _DEMO_EMAIL, "password": password},
            timeout=settings.dependency_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
        user = payload["user"]
        user_id = UUID(str(user["id"]))
        access_token = str(payload["access_token"])
    except httpx.HTTPError, KeyError, TypeError, ValueError:
        raise RuntimeError("Auth could not authenticate the demo customer.") from None
    return user_id, access_token


def _seed_request(quote_id: UUID) -> CreateBookingRequest:
    return CreateBookingRequest(
        quote_id=quote_id,
        travellers=[_CUSTOMER],
        payment=PaymentSelection(
            method="MOCK_CARD", mock_payment_token="mock_success_token"
        ),
    )


async def _create_demo_booking(
    session: Session,
    *,
    user_id: UUID,
    access_token: str,
    idempotency_key: str,
    catalog: CatalogClient,
    payment: PaymentClient,
) -> Booking:
    operation = get_operation(session, idempotency_key)
    if operation is not None:
        if (
            operation.user_id != user_id
            or operation.operation_type != OperationType.CREATE
        ):
            raise RuntimeError("A demo idempotency key is owned by another operation.")
        booking = get_booking(session, operation.booking_id)
        if booking is None:
            raise RuntimeError("The demo booking operation has no booking record.")
        if operation.status == OperationStatus.SUCCEEDED:
            return booking
        if operation.status == OperationStatus.FAILED:
            raise RuntimeError(
                "A prior demo booking attempt failed; inspect its status."
            )
        quote_id = booking.quote_id
    else:
        quote = await create_quote(
            session,
            user_id,
            QuoteRequest(
                booking_type=BookingType.FLIGHT,
                items=[
                    QuoteItemInput(
                        item_type=BookingItemType.FLIGHT,
                        source_item_id=_FLIGHT_ID,
                        quantity=1,
                    )
                ],
                travellers=[_CUSTOMER],
                start_date=date(2027, 6, 1),
            ),
            catalog,
            "booking-demo-seed",
        )
        quote_id = quote.quote_id

    booking, _replayed = await create_booking(
        session,
        user_id=user_id,
        request=_seed_request(quote_id),
        idempotency_key=idempotency_key,
        access_token=access_token,
        correlation_id="booking-demo-seed",
        catalog=catalog,
        payment=payment,
    )
    return booking


async def _seed(user_id: UUID, access_token: str) -> tuple[UUID, UUID]:
    settings = get_settings()
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(settings.dependency_timeout_seconds),
        follow_redirects=False,
    )
    catalog = CatalogClient(settings.catalog_base_url, http_client)
    payment = PaymentClient(settings.payment_base_url, http_client)
    factory = get_session_factory()
    try:
        with factory() as session:
            confirmed = await _create_demo_booking(
                session,
                user_id=user_id,
                access_token=access_token,
                idempotency_key=_CONFIRMED_KEY,
                catalog=catalog,
                payment=payment,
            )
            cancelled = await _create_demo_booking(
                session,
                user_id=user_id,
                access_token=access_token,
                idempotency_key=_CANCELLED_KEY,
                catalog=catalog,
                payment=payment,
            )
            cancel_operation_key = "booking-demo-seed-v1-cancel-operation"
            cancel_operation = get_operation(session, cancel_operation_key)
            if (
                cancel_operation is None
                or cancel_operation.status != OperationStatus.SUCCEEDED
            ):
                cancelled, _replayed = await cancel_booking(
                    session,
                    booking_id=cancelled.id,
                    user_id=user_id,
                    reason=_CANCEL_REASON,
                    idempotency_key=cancel_operation_key,
                    access_token=access_token,
                    correlation_id="booking-demo-seed",
                    catalog=catalog,
                    payment=payment,
                )
            if cancelled.status != BookingStatus.CANCELLED:
                raise RuntimeError("The demo history booking was not cancelled.")

            # This row is a historical display fixture: the real payment and
            # Catalog reservation were created and refunded before its dates
            # are moved into the past.
            cancelled.start_date = date.today() - timedelta(days=30)
            cancelled.end_date = cancelled.start_date
            cancelled.updated_at = datetime.now(UTC)
            session.commit()
            return confirmed.id, cancelled.id
    finally:
        await http_client.aclose()


def seed_bookings() -> tuple[UUID, UUID]:
    """Idempotently seed one active flight and one past cancelled booking."""
    user_id, access_token = _login()
    return asyncio.run(_seed(user_id, access_token))


def main() -> None:
    """CLI entry point for ``python -m app.db.seed``."""
    try:
        confirmed_id, cancelled_id = seed_bookings()
    except (BookingError, httpx.HTTPError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from None
    print(f"Seeded demo bookings: confirmed={confirmed_id}, cancelled={cancelled_id}")


if __name__ == "__main__":
    main()
