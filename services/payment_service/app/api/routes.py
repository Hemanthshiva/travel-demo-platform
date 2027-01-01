"""Authenticated quotes, credit management, transactions, and refunds."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.orm import Session

from ..db.models import PaymentStatus, PaymentTransaction
from ..schemas.payment import (
    CreditApplyRequest,
    CreditApplyResponse,
    CreditRestoreRequest,
    CreditRestoreResponse,
    DemoPaymentCardResponse,
    PaymentAuthorizationRequest,
    PaymentQuoteRequest,
    PaymentQuoteResponse,
    PaymentTransactionPage,
    PaymentTransactionResponse,
    PromotionalCreditResponse,
)
from ..services.payment_processing import (
    PaymentOperationError,
    apply_credit,
    authorize_payment,
    ensure_user_demo_cards,
    list_user_credits,
    list_user_demo_cards,
    list_user_transactions,
    quote_payment,
    refund_payment,
    restore_credits,
)
from .dependencies import SessionDependency, get_current_user_id

router = APIRouter(prefix="/api/v1/payments", tags=["payments"])
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[\x21-\x7e]+$"
    ),
]


def _owned_transaction(
    session: Session, transaction_id: UUID, user_id: UUID
) -> PaymentTransaction:
    transaction = session.get(PaymentTransaction, transaction_id)
    if transaction is None:
        raise PaymentOperationError("NOT_FOUND", "The payment was not found.", 404)
    if transaction.user_id != user_id:
        raise PaymentOperationError(
            "ACCESS_DENIED", "Access to this payment is denied.", 403
        )
    return transaction


@router.post("/quote", response_model=PaymentQuoteResponse)
def post_quote(
    request: PaymentQuoteRequest,
    user_id: CurrentUserId,
    session: SessionDependency,
) -> PaymentQuoteResponse:
    """Validate available credits and calculate subtotal, discount, and payable."""
    return quote_payment(session, user_id, request)


@router.post("/authorize", response_model=PaymentTransactionResponse)
def post_authorize(
    payment_request: PaymentAuthorizationRequest,
    user_id: CurrentUserId,
    session: SessionDependency,
    idempotency_key: IdempotencyKey,
    response: Response,
) -> PaymentTransactionResponse:
    """Authorize and immediately capture one deterministic mock operation."""
    transaction, replayed = authorize_payment(
        session, user_id, idempotency_key, payment_request
    )
    response.headers["Idempotent-Replay"] = str(replayed).lower()
    if transaction.status == PaymentStatus.DECLINED:
        raise PaymentOperationError(
            "PAYMENT_DECLINED", "The mock payment was declined.", 402
        )
    if transaction.status == PaymentStatus.FAILED:
        timed_out = payment_request.mock_payment_token == "mock_timeout_token"
        raise PaymentOperationError(
            "PAYMENT_FAILED",
            (
                "The mock payment timed out."
                if timed_out
                else "The mock payment could not be processed."
            ),
            504 if timed_out else 502,
        )
    return PaymentTransactionResponse.model_validate(transaction)


@router.get("/credits", response_model=list[PromotionalCreditResponse])
def get_credits(
    user_id: CurrentUserId, session: SessionDependency
) -> list[PromotionalCreditResponse]:
    """List the caller's active, unexpired promotional credits."""
    return [
        PromotionalCreditResponse.model_validate(credit)
        for credit in list_user_credits(session, user_id)
    ]


@router.get("/cards", response_model=list[DemoPaymentCardResponse])
def get_demo_cards(
    user_id: CurrentUserId, session: SessionDependency
) -> list[DemoPaymentCardResponse]:
    """List the caller's safe, pre-seeded fictional card profiles."""
    return [
        DemoPaymentCardResponse.model_validate(card)
        for card in list_user_demo_cards(session, user_id)
    ]


@router.post("/cards/demo", response_model=list[DemoPaymentCardResponse])
def post_demo_cards(
    user_id: CurrentUserId, session: SessionDependency
) -> list[DemoPaymentCardResponse]:
    """Provision safe fictional card profiles owned by the signed-in user."""
    cards = ensure_user_demo_cards(session, user_id)
    session.commit()
    return [DemoPaymentCardResponse.model_validate(card) for card in cards]


@router.post("/credits/apply", response_model=CreditApplyResponse)
def post_credit_apply(
    request: CreditApplyRequest,
    user_id: CurrentUserId,
    session: SessionDependency,
) -> CreditApplyResponse:
    """Validate a proposed discount without consuming credit."""
    return apply_credit(session, user_id, request)


@router.post("/credits/restore", response_model=CreditRestoreResponse)
def post_credit_restore(
    request: CreditRestoreRequest,
    user_id: CurrentUserId,
    session: SessionDependency,
    idempotency_key: IdempotencyKey,
    response: Response,
) -> CreditRestoreResponse:
    """Restore only un-restored promotional value allocated to an owned payment."""
    operation, replayed = restore_credits(session, user_id, request, idempotency_key)
    response.headers["Idempotent-Replay"] = str(replayed).lower()
    return CreditRestoreResponse(
        transaction_id=operation.transaction_id,
        amount_restored=operation.amount,
        restored_at=operation.created_at,
    )


@router.get("/transactions", response_model=PaymentTransactionPage)
def get_transactions(
    user_id: CurrentUserId,
    session: SessionDependency,
    booking_id: UUID | None = None,
    status: PaymentStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PaymentTransactionPage:
    """List only the caller's transactions with optional booking/status filters."""
    items, total = list_user_transactions(
        session,
        user_id,
        booking_id=booking_id,
        status=status,
        page=page,
        page_size=page_size,
    )
    return PaymentTransactionPage(
        items=[PaymentTransactionResponse.model_validate(item) for item in items],
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/transactions/{transaction_id}", response_model=PaymentTransactionResponse)
def get_transaction(
    transaction_id: UUID,
    user_id: CurrentUserId,
    session: SessionDependency,
) -> PaymentTransactionResponse:
    """Retrieve an owned payment transaction without internal credentials."""
    transaction = _owned_transaction(session, transaction_id, user_id)
    return PaymentTransactionResponse.model_validate(transaction)


@router.post(
    "/transactions/{transaction_id}/refund",
    response_model=PaymentTransactionResponse,
)
def post_refund(
    transaction_id: UUID,
    user_id: CurrentUserId,
    session: SessionDependency,
    idempotency_key: IdempotencyKey,
    response: Response,
) -> PaymentTransactionResponse:
    """Perform one idempotent mock refund and restore remaining credit amounts."""
    transaction, replayed = refund_payment(
        session, user_id, transaction_id, idempotency_key
    )
    response.headers["Idempotent-Replay"] = str(replayed).lower()
    return PaymentTransactionResponse.model_validate(transaction)
