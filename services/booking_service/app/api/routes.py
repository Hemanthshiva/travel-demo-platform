"""Authenticated quote and booking lifecycle endpoints."""

from datetime import date
from decimal import Decimal
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response

from ..clients.catalog import CatalogClient
from ..clients.payment import PaymentClient
from ..core.errors import BookingError
from ..db.models import Booking, BookingStatus, BookingType
from ..repositories.booking_repo import get_booking, list_bookings
from ..schemas.booking import (
    BookingItemResponse,
    BookingPage,
    BookingResponse,
    BookingUpdateRequest,
    CancellationResponse,
    CancelRequest,
    CreateBookingRequest,
    PaymentSelection,
    QuoteRequest,
    QuoteResponse,
    TravellerResponse,
)
from ..services.booking_orchestrator import (
    create_booking,
    retry_booking_payment,
    update_booking,
)
from ..services.cancellation_service import cancel_booking
from ..services.quote_service import create_quote
from .dependencies import SessionDependency, get_current_user_id

router = APIRouter(prefix="/api/v1/bookings", tags=["bookings"])
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]
IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=1,
        max_length=128,
        pattern=r"^[\x21-\x7e]+$",
    ),
]


def booking_response(booking: Booking) -> BookingResponse:
    """Project owner-visible fields and frozen Catalog snapshots."""
    return BookingResponse(
        id=booking.id,
        booking_reference=booking.booking_reference,
        user_id=booking.user_id,
        booking_type=booking.booking_type,
        status=booking.status,
        start_date=booking.start_date,
        end_date=booking.end_date,
        total_amount=booking.total_amount,
        promotional_credit_amount=booking.promotional_credit_amount,
        payment_amount=booking.payment_amount,
        currency=booking.currency,
        cancellation_deadline=booking.cancellation_deadline,
        contact_email=booking.contact_email,
        created_at=booking.created_at,
        updated_at=booking.updated_at,
        items=[
            BookingItemResponse(
                id=item.id,
                item_type=item.item_type,
                source_item_id=item.source_item_id,
                item_snapshot=item.item_snapshot,
                quantity=item.quantity,
                unit_price=item.unit_price,
                total_price=item.total_price,
            )
            for item in booking.items
        ],
        travellers=[
            TravellerResponse(
                id=traveller.id,
                first_name=traveller.first_name,
                last_name=traveller.last_name,
                date_of_birth=traveller.date_of_birth,
                nationality=traveller.nationality,
                traveller_type=traveller.traveller_type,
            )
            for traveller in booking.travellers
        ],
    )


def _catalog(request: Request) -> CatalogClient:
    return cast(CatalogClient, request.app.state.catalog_client)


def _payment(request: Request) -> PaymentClient:
    return cast(PaymentClient, request.app.state.payment_client)


def _access_token(request: Request) -> str:
    authorization = request.headers.get("Authorization", "")
    scheme, separator, token = authorization.partition(" ")
    return token if separator and scheme.lower() == "bearer" else ""


@router.post("/quote", response_model=QuoteResponse)
async def post_quote(
    body: QuoteRequest,
    request: Request,
    user_id: CurrentUserId,
    session: SessionDependency,
) -> QuoteResponse:
    """Return a short-lived Catalog-backed price and availability quote."""
    return await create_quote(
        session,
        user_id,
        body,
        _catalog(request),
        request.state.correlation_id,
    )


@router.post("", response_model=BookingResponse, status_code=201)
async def post_booking(
    body: CreateBookingRequest,
    request: Request,
    response: Response,
    user_id: CurrentUserId,
    session: SessionDependency,
    idempotency_key: IdempotencyKey,
) -> BookingResponse:
    """Create a booking, reserve inventory, and capture its mock payment."""
    booking, replayed = await create_booking(
        session,
        user_id=user_id,
        request=body,
        idempotency_key=idempotency_key,
        access_token=_access_token(request),
        correlation_id=request.state.correlation_id,
        catalog=_catalog(request),
        payment=_payment(request),
    )
    response.headers["Idempotent-Replay"] = str(replayed).lower()
    return booking_response(booking)


@router.get("", response_model=BookingPage)
@router.get("/", response_model=BookingPage, include_in_schema=False)
def get_bookings(
    user_id: CurrentUserId,
    session: SessionDependency,
    status: BookingStatus | None = None,
    booking_type: BookingType | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> BookingPage:
    """List the caller's bookings with optional state/type/date filters."""
    if from_date is not None and to_date is not None and to_date < from_date:
        raise BookingError(
            "VALIDATION_ERROR", "to_date must not precede from_date.", 422
        )
    bookings, total = list_bookings(
        session,
        user_id,
        status=status,
        booking_type=booking_type,
        from_date=from_date,
        to_date=to_date,
        page=page,
        page_size=page_size,
    )
    return BookingPage(
        items=[booking_response(booking) for booking in bookings],
        page=page,
        page_size=page_size,
        total=total,
        pages=(total + page_size - 1) // page_size,
    )


@router.get("/{booking_id}", response_model=BookingResponse)
def get_booking_details(
    booking_id: UUID,
    user_id: CurrentUserId,
    session: SessionDependency,
) -> BookingResponse:
    """Return full details only for the authenticated booking owner."""
    booking = get_booking(session, booking_id)
    if booking is None:
        raise BookingError("NOT_FOUND", "The booking was not found.", 404)
    if booking.user_id != user_id:
        raise BookingError("ACCESS_DENIED", "Access to this booking is denied.", 403)
    return booking_response(booking)


@router.post("/{booking_id}/payment", response_model=BookingResponse)
async def post_booking_payment(
    booking_id: UUID,
    body: PaymentSelection,
    request: Request,
    response: Response,
    user_id: CurrentUserId,
    session: SessionDependency,
    idempotency_key: IdempotencyKey,
) -> BookingResponse:
    """Retry payment for an owned pending booking."""
    booking, replayed = await retry_booking_payment(
        session,
        booking_id=booking_id,
        user_id=user_id,
        payment_selection=body,
        idempotency_key=idempotency_key,
        access_token=_access_token(request),
        correlation_id=request.state.correlation_id,
        catalog=_catalog(request),
        payment=_payment(request),
    )
    response.headers["Idempotent-Replay"] = str(replayed).lower()
    return booking_response(booking)


@router.patch("/{booking_id}", response_model=BookingResponse)
def patch_booking(
    booking_id: UUID,
    body: BookingUpdateRequest,
    user_id: CurrentUserId,
    session: SessionDependency,
) -> BookingResponse:
    """Update traveller/contact details without altering charged inventory."""
    booking = update_booking(
        session,
        booking_id=booking_id,
        user_id=user_id,
        travellers=body.travellers,
        contact_email=body.contact_email,
        update_contact_email="contact_email" in body.model_fields_set,
    )
    return booking_response(booking)


@router.post("/{booking_id}/cancel", response_model=CancellationResponse)
async def post_cancel(
    booking_id: UUID,
    request: Request,
    response: Response,
    user_id: CurrentUserId,
    session: SessionDependency,
    idempotency_key: IdempotencyKey,
    body: CancelRequest | None = None,
) -> CancellationResponse:
    """Refund a cancellable booking and release its Catalog reservation."""
    booking, replayed = await cancel_booking(
        session,
        booking_id=booking_id,
        user_id=user_id,
        reason=body.reason if body is not None else None,
        idempotency_key=idempotency_key,
        access_token=_access_token(request),
        correlation_id=request.state.correlation_id,
        catalog=_catalog(request),
        payment=_payment(request),
    )
    response.headers["Idempotent-Replay"] = str(replayed).lower()
    has_payment = booking.payment_transaction_id is not None
    return CancellationResponse(
        cancelled_ref=booking.booking_reference,
        refund_amount=(booking.payment_amount if has_payment else Decimal("0.00")),
        promo_restored=(
            booking.promotional_credit_amount if has_payment else Decimal("0.00")
        ),
        status=booking.status,
    )
