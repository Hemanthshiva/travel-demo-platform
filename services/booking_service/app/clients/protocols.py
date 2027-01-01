"""Structural interfaces for injectable Booking downstream clients."""

from datetime import date
from typing import Protocol
from uuid import UUID

from ..db.models import BookingItemType
from ..schemas.booking import PaymentSelection
from .catalog import CatalogBookingItem
from .payment import PaymentResult


class CatalogGateway(Protocol):
    """Catalog operations used by quote and booking workflows."""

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
    ) -> CatalogBookingItem: ...

    async def reserve_inventory(
        self,
        *,
        booking_id: UUID,
        items: list[dict[str, object]],
        idempotency_key: str,
        correlation_id: str,
    ) -> None: ...

    async def confirm_reservation(
        self, *, booking_id: UUID, idempotency_key: str, correlation_id: str
    ) -> None: ...

    async def release_reservation(
        self, *, booking_id: UUID, idempotency_key: str, correlation_id: str
    ) -> None: ...


class PaymentGateway(Protocol):
    """Mock-payment operations used by create and cancel workflows."""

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
    ) -> PaymentResult: ...

    async def refund(
        self,
        *,
        transaction_id: UUID,
        access_token: str,
        idempotency_key: str,
        correlation_id: str,
    ) -> PaymentResult: ...
