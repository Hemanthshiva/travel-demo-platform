"""Typed adapter for mock Payment authorization and refunds."""

from datetime import datetime
from decimal import Decimal
from typing import cast
from uuid import UUID

import httpx
from pydantic import BaseModel

from ..core.circuit_breaker import CircuitBreaker, CircuitOpen
from ..core.errors import BookingError, DependencyUnavailable
from ..schemas.booking import PaymentSelection


class PaymentResult(BaseModel):
    """Safe transaction projection returned from Payment Service."""

    transaction_id: UUID
    reference: str
    status: str
    amount_applied: Decimal
    payment_method: str
    created_at: datetime
    booking_id: UUID
    currency: str


class PaymentClient:
    """Forward mock-only operations and preserve auth/correlation/idempotency."""

    def __init__(self, base_url: str, client: httpx.AsyncClient) -> None:
        self._base_url = base_url.rstrip("/")
        self._client = client
        self._breaker = CircuitBreaker()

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
        """Authorize a booking using Payment's idempotent mock-only API."""
        payment_method: dict[str, object] = {
            "type": payment.method,
            "promotional_credit_amount": str(payment.promotional_credit_amount),
        }
        if payment.mock_payment_token is not None:
            payment_method["mock_payment_token"] = payment.mock_payment_token
        if payment.demo_card_id is not None:
            payment_method["demo_card_id"] = str(payment.demo_card_id)
        payload = {
            "booking_id": str(booking_id),
            "user_id": str(user_id),
            "payment_method": payment_method,
            "total_amount": total_amount,
            "currency": currency,
        }
        try:
            self._breaker.before_call()
            response = await self._client.post(
                f"{self._base_url}/api/v1/payments/authorize",
                json=payload,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Idempotency-Key": idempotency_key,
                    "X-Correlation-ID": correlation_id,
                },
            )
        except httpx.RequestError, CircuitOpen:
            self._breaker.record_failure()
            raise DependencyUnavailable from None
        return self._parse_result(response)

    async def refund(
        self,
        *,
        transaction_id: UUID,
        access_token: str,
        idempotency_key: str,
        correlation_id: str,
    ) -> PaymentResult:
        """Request an idempotent full refund for a successful transaction."""
        try:
            self._breaker.before_call()
            response = await self._client.post(
                f"{self._base_url}/api/v1/payments/transactions/{transaction_id}/refund",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Idempotency-Key": idempotency_key,
                    "X-Correlation-ID": correlation_id,
                },
            )
        except httpx.RequestError, CircuitOpen:
            self._breaker.record_failure()
            raise DependencyUnavailable from None
        return self._parse_result(response)

    async def check_ready(self) -> bool:
        """Check Payment health/readiness and update circuit state."""
        try:
            self._breaker.before_call()
            response = await self._client.get(f"{self._base_url}/health/ready")
        except httpx.RequestError, CircuitOpen:
            self._breaker.record_failure()
            return False
        if response.status_code == 200:
            self._breaker.record_success()
            return True
        self._breaker.record_failure()
        return False

    def _parse_result(self, response: httpx.Response) -> PaymentResult:
        try:
            payload = response.json()
        except ValueError:
            self._breaker.record_failure()
            raise DependencyUnavailable from None
        if response.status_code in {200, 201}:
            try:
                if not isinstance(payload, dict):
                    raise ValueError
                result = PaymentResult.model_validate(cast(dict[str, object], payload))
            except ValueError, TypeError:
                self._breaker.record_failure()
                raise DependencyUnavailable from None
            self._breaker.record_success()
            return result
        code = "PAYMENT_FAILED"
        message = "The payment operation could not be completed."
        if isinstance(payload, dict):
            error = payload.get("error")
            if isinstance(error, dict):
                candidate_code = error.get("code")
                candidate_message = error.get("message")
                if isinstance(candidate_code, str):
                    code = candidate_code
                if isinstance(candidate_message, str):
                    message = candidate_message
        if code in {"PAYMENT_DECLINED", "PAYMENT_FAILED"}:
            self._breaker.record_success()
            raise BookingError(code, message, response.status_code)
        if code in {"UNAUTHORIZED", "ACCESS_DENIED"}:
            self._breaker.record_success()
            raise BookingError(code, message, response.status_code)
        if response.status_code in {409, 422}:
            self._breaker.record_success()
            raise BookingError(code, message, response.status_code)
        self._breaker.record_failure()
        raise DependencyUnavailable
