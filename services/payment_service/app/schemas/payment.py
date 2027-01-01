"""Validated request and response models for payment and credit operations."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..db.models import (
    CardBrand,
    PaymentMethodType,
    PaymentStatus,
    PromotionalCreditStatus,
)

Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
Currency = Annotated[str, Field(min_length=3, max_length=3, pattern="^[A-Z]{3}$")]
MockPaymentToken = Literal[
    "mock_success_token",
    "mock_declined_token",
    "mock_failed_token",
    "mock_timeout_token",
]


class StrictRequest(BaseModel):
    """Reject unsupported properties such as real card numbers or CVVs."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")


class CurrencyRequest(StrictRequest):
    """Normalize and validate ISO-4217-shaped currency codes."""

    currency: Currency = "GBP"

    @field_validator("currency", mode="before")
    @classmethod
    def uppercase_currency(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value


class PaymentQuoteRequest(CurrencyRequest):
    """Request a validated subtotal, credit discount, and payable amount."""

    booking_id: UUID
    total_amount: Money
    promotional_credit_amount: Money = Decimal("0.00")
    payment_amount: Money

    @model_validator(mode="after")
    def validate_payment_breakdown(self) -> PaymentQuoteRequest:
        if self.promotional_credit_amount > self.total_amount:
            raise ValueError("Promotional credit cannot exceed the subtotal")
        if self.promotional_credit_amount + self.payment_amount != self.total_amount:
            raise ValueError("Payment amount and credit must sum to the subtotal")
        return self


class CreditApplyRequest(CurrencyRequest):
    """Check a proposed credit deduction without mutating balances."""

    subtotal: Money
    promotional_credit_amount: Money

    @model_validator(mode="after")
    def credit_does_not_exceed_subtotal(self) -> CreditApplyRequest:
        if self.promotional_credit_amount > self.subtotal:
            raise ValueError("Promotional credit cannot exceed the subtotal")
        return self


class PaymentMethodRequest(StrictRequest):
    """Mock payment selection, optionally bound to an owned saved demo card."""

    type: PaymentMethodType
    demo_card_id: UUID | None = None
    mock_payment_token: MockPaymentToken | None = None
    promotional_credit_amount: Money = Decimal("0.00")


class PaymentAuthorizationRequest(CurrencyRequest):
    """Authorize a caller-owned booking using a mock method and optional credit."""

    booking_id: UUID
    user_id: UUID
    payment_method: PaymentMethodRequest
    total_amount: Money

    @model_validator(mode="after")
    def validate_payment_method_breakdown(self) -> PaymentAuthorizationRequest:
        credit_amount = self.payment_method.promotional_credit_amount
        if credit_amount > self.total_amount:
            raise ValueError("Promotional credit cannot exceed the total amount")
        remaining = self.total_amount - credit_amount
        if remaining == 0:
            expected = PaymentMethodType.PROMO_CREDIT
            if (
                self.payment_method.mock_payment_token is not None
                or self.payment_method.demo_card_id is not None
            ):
                raise ValueError("Credit-only payments do not accept card details")
        elif credit_amount == 0:
            expected = PaymentMethodType.MOCK_CARD
            if (
                self.payment_method.mock_payment_token is None
                and self.payment_method.demo_card_id is None
            ):
                raise ValueError("A saved demo card or mock payment token is required")
        else:
            expected = PaymentMethodType.COMBINED
            if (
                self.payment_method.mock_payment_token is None
                and self.payment_method.demo_card_id is None
            ):
                raise ValueError("A saved demo card or mock payment token is required")
        if self.payment_method.type != expected:
            raise ValueError("Payment method type does not match the payment breakdown")
        return self

    @property
    def promotional_credit_amount(self) -> Decimal:
        """Return the amount selected from promotional credits."""
        return self.payment_method.promotional_credit_amount

    @property
    def payment_amount(self) -> Decimal:
        """Return the remaining amount sent to the mock card processor."""
        return self.total_amount - self.promotional_credit_amount

    @property
    def mock_payment_token(self) -> MockPaymentToken | None:
        """Return the nested mock token for the internal processor only."""
        return self.payment_method.mock_payment_token


class PaymentQuoteResponse(BaseModel):
    """Calculated payment breakdown and applied promotional amount."""

    subtotal: Decimal
    discount: Decimal
    payable: Decimal
    currency: str
    credits_applied: Decimal


class PaymentTransactionResponse(BaseModel):
    """Safe transaction projection with no mock token or idempotency key."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        from_attributes=True, populate_by_name=True
    )

    transaction_id: UUID = Field(validation_alias="id")
    reference: str = Field(validation_alias="transaction_reference")
    status: PaymentStatus
    amount_applied: Decimal = Field(validation_alias="amount")
    payment_method: PaymentMethodType = Field(validation_alias="payment_method_type")
    created_at: datetime
    booking_id: UUID
    currency: str


class DemoPaymentCardResponse(BaseModel):
    """Safe display projection for one saved fictional card."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: UUID
    cardholder_name: str
    brand: CardBrand
    last_four: str
    expiry_month: int
    expiry_year: int


class PromotionalCreditResponse(BaseModel):
    """Safe view of the current user's available promotional credit."""

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)

    id: UUID
    credit_code: str
    balance: Decimal
    currency: str
    expires_at: datetime
    status: PromotionalCreditStatus


class CreditApplyResponse(BaseModel):
    """Result of checking whether a proposed credit deduction is available."""

    subtotal: Decimal
    discount: Decimal
    payable: Decimal
    currency: str
    credits_applied: Decimal


class CreditRestoreRequest(StrictRequest):
    """Restore a previously allocated amount during a cancellation flow."""

    transaction_id: UUID
    amount: PositiveMoney


class CreditRestoreResponse(BaseModel):
    """Result of one idempotent promotional-credit restoration."""

    transaction_id: UUID
    amount_restored: Decimal
    restored_at: datetime


class PaymentTransactionPage(BaseModel):
    """Paginated transaction list for the authenticated user."""

    items: list[PaymentTransactionResponse]
    page: int
    page_size: int
    total: int
    pages: int
