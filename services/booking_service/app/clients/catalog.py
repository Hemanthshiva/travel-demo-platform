"""Typed HTTP adapter for Catalog availability, pricing, and reservations."""

from datetime import date
from decimal import Decimal
from typing import cast
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict

from ..core.circuit_breaker import CircuitBreaker, CircuitOpen
from ..core.config import get_settings
from ..core.errors import BookingError, DependencyUnavailable
from ..db.models import BookingItemType


class CatalogBookingItem(BaseModel):
    """Catalog-owned inventory projection used for quote snapshots."""

    model_config = ConfigDict(extra="forbid")

    item_type: BookingItemType
    source_item_id: UUID
    display_name: str
    unit_price: Decimal
    currency: str
    total_price: Decimal
    start_date: date
    end_date: date | None
    item_snapshot: dict[str, object]


class CatalogClient:
    """Call Catalog's read-only quote and inventory reservation endpoints."""

    def __init__(self, base_url: str, client: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = client
        self._breaker = CircuitBreaker()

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
        """Check selected inventory and return its current server price/snapshot."""
        params: dict[str, str | int] = {"quantity": quantity, "guests": guests}
        if start_date is not None:
            params["start_date"] = start_date.isoformat()
        if end_date is not None:
            params["end_date"] = end_date.isoformat()
        try:
            self._breaker.before_call()
            response = await self._client.get(
                f"{self._base_url}/api/v1/booking-items/{item_type.value}/{item_id}",
                params=params,
                headers={"X-Correlation-ID": correlation_id},
            )
        except httpx.RequestError, CircuitOpen:
            self._breaker.record_failure()
            raise DependencyUnavailable from None
        if response.status_code == 404:
            self._breaker.record_success()
            raise BookingError(
                "NOT_FOUND", "A selected catalog item was not found.", 404
            )
        if response.status_code == 409:
            self._breaker.record_success()
            raise BookingError(
                "BOOKING_NOT_AVAILABLE",
                "The selected travel item is no longer available.",
                409,
            )
        if response.status_code >= 500 or response.status_code != 200:
            self._breaker.record_failure()
            raise DependencyUnavailable
        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError
            result = CatalogBookingItem.model_validate(cast(dict[str, object], payload))
        except ValueError, TypeError:
            self._breaker.record_failure()
            raise DependencyUnavailable from None
        self._breaker.record_success()
        return result

    async def reserve_inventory(
        self,
        *,
        booking_id: UUID,
        items: list[dict[str, object]],
        idempotency_key: str,
        correlation_id: str,
    ) -> None:
        """Atomically reserve each Catalog inventory line for a booking."""
        lines = [
            {
                "item_type": str(item["item_type"]),
                "source_item_id": str(item["source_item_id"]),
                "quantity": int(str(item["quantity"])),
            }
            for item in items
        ]
        await self._reservation_request(
            "POST",
            "/api/v1/booking-reservations",
            {"booking_id": str(booking_id), "items": lines},
            idempotency_key,
            correlation_id,
        )

    async def confirm_reservation(
        self, *, booking_id: UUID, idempotency_key: str, correlation_id: str
    ) -> None:
        """Finalize a held inventory reservation after Payment succeeds."""
        await self._reservation_request(
            "POST",
            f"/api/v1/booking-reservations/{booking_id}/confirm",
            {},
            idempotency_key,
            correlation_id,
        )

    async def release_reservation(
        self, *, booking_id: UUID, idempotency_key: str, correlation_id: str
    ) -> None:
        """Release a failed/cancelled booking's held inventory exactly once."""
        await self._reservation_request(
            "POST",
            f"/api/v1/booking-reservations/{booking_id}/release",
            {},
            idempotency_key,
            correlation_id,
        )

    async def _reservation_request(
        self,
        method: str,
        path: str,
        payload: dict[str, object],
        idempotency_key: str,
        correlation_id: str,
    ) -> None:
        """Call a Catalog mutation without logging its item payload."""
        service_token = get_settings().catalog_service_token.get_secret_value()
        try:
            self._breaker.before_call()
            response = await self._client.request(
                method,
                f"{self._base_url}{path}",
                json=payload,
                headers={
                    "Idempotency-Key": idempotency_key,
                    "X-Correlation-ID": correlation_id,
                    "X-Booking-Service-Token": service_token,
                },
            )
        except httpx.RequestError, CircuitOpen:
            self._breaker.record_failure()
            raise DependencyUnavailable from None
        if response.status_code in {200, 201, 204}:
            self._breaker.record_success()
            return
        if (
            method == "POST"
            and path.endswith("/release")
            and response.status_code == 404
        ):
            self._breaker.record_success()
            return
        if response.status_code == 409:
            self._breaker.record_success()
            try:
                body = response.json()
            except ValueError:
                body = {}
            error = body.get("error") if isinstance(body, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            if code == "BOOKING_NOT_AVAILABLE":
                raise BookingError(
                    "BOOKING_NOT_AVAILABLE",
                    "The selected travel item is no longer available.",
                    409,
                )
            if code == "IDEMPOTENCY_CONFLICT":
                raise BookingError(
                    "IDEMPOTENCY_CONFLICT",
                    "The inventory operation key was already used.",
                    409,
                )
            if code == "INVALID_STATE_TRANSITION":
                raise BookingError(
                    code, "The inventory reservation has an invalid state.", 409
                )
        self._breaker.record_failure()
        raise DependencyUnavailable

    async def check_ready(self, correlation_id: str) -> bool:
        """Check Catalog health/readiness and update circuit state."""
        try:
            self._breaker.before_call()
            response = await self._client.get(
                f"{self._base_url}/health/ready",
                headers={"X-Correlation-ID": correlation_id},
            )
        except httpx.RequestError, CircuitOpen:
            self._breaker.record_failure()
            return False
        if response.status_code == 200:
            self._breaker.record_success()
            return True
        self._breaker.record_failure()
        return False
