"""Payment Service API and idempotency tests over isolated SQLite."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient, MockTransport
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.payment_service.app.clients.auth_service import AuthServiceClient
from services.payment_service.app.core.config import get_settings
from services.payment_service.app.db.models import (
    Base,
    CardBrand,
    CreditRestoreOperation,
    DemoPaymentCard,
    PaymentStatus,
    PaymentTransaction,
    PromotionalCredit,
    PromotionalCreditStatus,
)
from services.payment_service.app.db.session import get_session
from services.payment_service.app.main import app

_USER_ONE = UUID("21f0c37a-97bf-4e02-9e93-297ff6153001")
_USER_TWO = UUID("21f0c37a-97bf-4e02-9e93-297ff6153002")
_REVOKED_SESSION = UUID("21f0c37a-97bf-4e02-9e93-297ff6153099")
@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory() as session:
        session.execute(
            insert(Base.metadata.tables["users"]),
            [{"id": _USER_ONE}, {"id": _USER_TWO}],
        )
        session.commit()
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest_asyncio.fixture
async def client(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv(
        "AUTH_JWT_SECRET_KEY", "payment-service-test-secret-over-32-bytes"
    )
    monkeypatch.setenv("AUTH_JWT_ISSUER", "travel-app-auth-service")
    monkeypatch.setenv("AUTH_JWT_AUDIENCE", "travel-app-api")
    get_settings.cache_clear()

    def override_session() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session

    async def auth_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health/ready":
            return httpx.Response(200, json={"status": "ready"})
        assert request.headers["x-correlation-id"]
        token = request.headers["authorization"].removeprefix("Bearer ")
        claims = jwt.decode(
            token,
            get_settings().auth_jwt_secret_key.get_secret_value(),
            algorithms=["HS256"],
            issuer=get_settings().auth_jwt_issuer,
            audience=get_settings().auth_jwt_audience,
        )
        if claims["sid"] == str(_REVOKED_SESSION):
            return httpx.Response(401, json={"detail": "revoked"})
        return httpx.Response(200, json={"user_id": claims["sub"]})

    auth_http_client = AsyncClient(transport=MockTransport(auth_handler))
    app.state.auth_service_client = AuthServiceClient(
        "http://auth-service:8000", auth_http_client
    )
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        if hasattr(app.state, "auth_service_client"):
            del app.state.auth_service_client
        await auth_http_client.aclose()
        get_settings.cache_clear()


def auth_headers(user_id: UUID, session_id: UUID | None = None) -> dict[str, str]:
    settings = get_settings()
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(user_id),
            "role": "CUSTOMER",
            "jti": str(uuid4()),
            "sid": str(session_id or uuid4()),
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "iss": settings.auth_jwt_issuer,
            "aud": settings.auth_jwt_audience,
            "type": "access",
        },
        settings.auth_jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def authorization_payload(
    *,
    user_id: UUID = _USER_ONE,
    booking_id: UUID | None = None,
    total_amount: str = "80.00",
    promotional_credit_amount: str = "50.00",
    token: str | None = "mock_success_token",
    demo_card_id: UUID | None = None,
    method_type: str = "COMBINED",
) -> dict[str, object]:
    method: dict[str, object] = {
        "type": method_type,
        "promotional_credit_amount": promotional_credit_amount,
    }
    if token is not None:
        method["mock_payment_token"] = token
    if demo_card_id is not None:
        method["demo_card_id"] = str(demo_card_id)
    return {
        "booking_id": str(booking_id or uuid4()),
        "user_id": str(user_id),
        "payment_method": method,
        "total_amount": total_amount,
        "currency": "GBP",
    }


def add_demo_card(
    session_factory: sessionmaker[Session],
    user_id: UUID,
    *,
    brand: CardBrand = CardBrand.VISA,
    last_four: str = "4242",
    expiry_month: int = 12,
    expiry_year: int | None = None,
) -> DemoPaymentCard:
    card = DemoPaymentCard(
        user_id=user_id,
        card_key=f"{brand.value.lower()}-{last_four}",
        cardholder_name="DEMO CUSTOMER",
        brand=brand,
        last_four=last_four,
        expiry_month=expiry_month,
        expiry_year=expiry_year or datetime.now(UTC).year + 3,
    )
    with session_factory() as session:
        session.add(card)
        session.commit()
        session.refresh(card)
    return card


def quote_payload(
    *,
    total_amount: str = "80.00",
    promotional_credit_amount: str = "50.00",
    booking_id: UUID | None = None,
) -> dict[str, object]:
    return {
        "booking_id": str(booking_id or uuid4()),
        "total_amount": total_amount,
        "currency": "GBP",
        "promotional_credit_amount": promotional_credit_amount,
        "payment_amount": str(
            Decimal(total_amount) - Decimal(promotional_credit_amount)
        ),
    }


def add_credit(
    session_factory: sessionmaker[Session],
    user_id: UUID = _USER_ONE,
    balance: Decimal = Decimal("60.00"),
    *,
    currency: str = "GBP",
    expires_at: datetime | None = None,
    status: PromotionalCreditStatus = PromotionalCreditStatus.ACTIVE,
    code: str | None = None,
) -> UUID:
    credit_id = uuid4()
    with session_factory() as session:
        session.add(
            PromotionalCredit(
                id=credit_id,
                user_id=user_id,
                credit_code=code or f"TEST-{credit_id.hex[:8]}",
                balance=balance,
                currency=currency,
                expires_at=expires_at or datetime.now(UTC) + timedelta(days=30),
                status=status,
            )
        )
        session.commit()
    return credit_id


def authorization_headers(user_id: UUID, key: str) -> dict[str, str]:
    return {**auth_headers(user_id), "Idempotency-Key": key}


@pytest.mark.asyncio
async def test_combined_authorization_refund_and_idempotency(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    credit_id = add_credit(session_factory)
    headers = authorization_headers(_USER_ONE, "payment-one")
    payload = authorization_payload()

    created = await client.post(
        "/api/v1/payments/authorize", headers=headers, json=payload
    )
    assert created.status_code == 200, created.text
    transaction = created.json()
    assert transaction["status"] == PaymentStatus.CAPTURED
    assert transaction["amount_applied"] == "80.00"
    assert transaction["payment_method"] == "COMBINED"
    assert "mock_payment_token" not in transaction
    assert "mock_success_token" not in created.text
    transaction_id = transaction["transaction_id"]

    equivalent_payload = authorization_payload(
        booking_id=UUID(str(payload["booking_id"])),
        total_amount="80.0",
        promotional_credit_amount="50.0",
    )
    repeated = await client.post(
        "/api/v1/payments/authorize", headers=headers, json=equivalent_payload
    )
    assert repeated.status_code == 200
    assert repeated.json()["transaction_id"] == transaction_id
    assert repeated.headers["idempotent-replay"] == "true"

    conflict = await client.post(
        "/api/v1/payments/authorize",
        headers=headers,
        json=authorization_payload(
            booking_id=UUID(str(payload["booking_id"])),
            total_amount="90.00",
            promotional_credit_amount="50.00",
        ),
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    foreign_read = await client.get(
        f"/api/v1/payments/transactions/{transaction_id}",
        headers=auth_headers(_USER_TWO),
    )
    assert foreign_read.status_code == 403
    assert foreign_read.json()["error"]["code"] == "ACCESS_DENIED"
    missing = await client.get(
        f"/api/v1/payments/transactions/{uuid4()}", headers=auth_headers(_USER_ONE)
    )
    assert missing.status_code == 404

    transaction_list = await client.get(
        "/api/v1/payments/transactions?status=CAPTURED",
        headers=auth_headers(_USER_ONE),
    )
    assert transaction_list.status_code == 200
    assert transaction_list.json()["total"] == 1
    assert len(transaction_list.json()["items"]) == 1

    with session_factory() as session:
        credit = session.get(PromotionalCredit, credit_id)
        assert credit is not None
        assert credit.balance == Decimal("10.00")

    refund_url = f"/api/v1/payments/transactions/{transaction_id}/refund"
    refund_headers = authorization_headers(_USER_ONE, "refund-one")
    refunded = await client.post(refund_url, headers=refund_headers)
    assert refunded.status_code == 200, refunded.text
    assert refunded.json()["status"] == PaymentStatus.REFUNDED
    repeated_refund = await client.post(refund_url, headers=refund_headers)
    assert repeated_refund.status_code == 200
    assert repeated_refund.headers["idempotent-replay"] == "true"

    with session_factory() as session:
        credit = session.get(PromotionalCredit, credit_id)
        assert credit is not None
        assert credit.balance == Decimal("60.00")
        transactions = session.scalars(select(PaymentTransaction)).all()
        assert len(transactions) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("token", "status_code", "error_code", "stored_status"),
    [
        ("mock_success_token", 200, None, PaymentStatus.CAPTURED),
        ("mock_declined_token", 402, "PAYMENT_DECLINED", PaymentStatus.DECLINED),
        ("mock_failed_token", 502, "PAYMENT_FAILED", PaymentStatus.FAILED),
        ("mock_timeout_token", 504, "PAYMENT_FAILED", PaymentStatus.FAILED),
    ],
)
async def test_all_mock_card_outcomes_are_deterministic(
    client: AsyncClient,
    session_factory: sessionmaker[Session],
    token: str,
    status_code: int,
    error_code: str | None,
    stored_status: PaymentStatus,
) -> None:
    result = await client.post(
        "/api/v1/payments/authorize",
        headers=authorization_headers(_USER_ONE, f"outcome-{token}"),
        json=authorization_payload(
            total_amount="30.00",
            promotional_credit_amount="0.00",
            token=token,
            method_type="MOCK_CARD",
        ),
    )
    assert result.status_code == status_code
    if error_code is not None:
        assert result.json()["error"]["code"] == error_code
    assert token not in result.text
    with session_factory() as session:
        transaction = session.scalar(select(PaymentTransaction))
        assert transaction is not None
        assert transaction.status == stored_status
        assert transaction.mock_payment_token == token


@pytest.mark.asyncio
async def test_quote_apply_and_credit_listing_are_user_scoped(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    add_credit(session_factory, balance=Decimal("50.00"), code="WELCOME50")
    add_credit(session_factory, user_id=_USER_TWO, balance=Decimal("75.00"))
    headers = auth_headers(_USER_ONE)

    credits = await client.get("/api/v1/payments/credits", headers=headers)
    assert credits.status_code == 200
    assert len(credits.json()) == 1
    assert credits.json()[0]["credit_code"] == "WELCOME50"

    quote = await client.post(
        "/api/v1/payments/quote",
        headers=headers,
        json=quote_payload(),
    )
    assert quote.status_code == 200, quote.text
    assert quote.json() == {
        "subtotal": "80.00",
        "discount": "50.00",
        "payable": "30.00",
        "currency": "GBP",
        "credits_applied": "50.00",
    }

    applied = await client.post(
        "/api/v1/payments/credits/apply",
        headers=headers,
        json={"subtotal": "80.00", "promotional_credit_amount": "25.00"},
    )
    assert applied.status_code == 200
    assert applied.json()["payable"] == "55.00"

    inconsistent_quote = await client.post(
        "/api/v1/payments/quote",
        headers=headers,
        json={
            **quote_payload(),
            "payment_amount": "29.00",
        },
    )
    assert inconsistent_quote.status_code == 422
    assert inconsistent_quote.json()["error"]["code"] == "VALIDATION_ERROR"

    insufficient = await client.post(
        "/api/v1/payments/credits/apply",
        headers=headers,
        json={"subtotal": "80.00", "promotional_credit_amount": "60.00"},
    )
    assert insufficient.status_code == 422
    assert insufficient.json()["error"]["code"] == "INSUFFICIENT_CREDITS"


@pytest.mark.asyncio
async def test_expired_credit_is_rejected_and_not_listed(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    add_credit(
        session_factory,
        balance=Decimal("50.00"),
        expires_at=datetime.now(UTC) - timedelta(days=1),
        status=PromotionalCreditStatus.EXPIRED,
    )
    headers = auth_headers(_USER_ONE)
    credits = await client.get("/api/v1/payments/credits", headers=headers)
    assert credits.status_code == 200
    assert credits.json() == []
    expired = await client.post(
        "/api/v1/payments/quote",
        headers=headers,
        json=quote_payload(total_amount="50.00", promotional_credit_amount="50.00"),
    )
    assert expired.status_code == 422
    assert expired.json()["error"]["code"] == "EXPIRED_CREDIT"


@pytest.mark.asyncio
async def test_credit_only_and_partial_restore_are_idempotent(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    credit_id = add_credit(session_factory, balance=Decimal("80.00"))
    credit_only = await client.post(
        "/api/v1/payments/authorize",
        headers=authorization_headers(_USER_ONE, "credit-only"),
        json=authorization_payload(
            total_amount="80.00",
            promotional_credit_amount="80.00",
            token=None,
            method_type="PROMO_CREDIT",
        ),
    )
    assert credit_only.status_code == 200, credit_only.text
    assert credit_only.json()["payment_method"] == "PROMO_CREDIT"
    transaction_id = credit_only.json()["transaction_id"]

    restore_url = "/api/v1/payments/credits/restore"
    restore_headers = authorization_headers(_USER_ONE, "restore-partial")
    restore_body = {"transaction_id": transaction_id, "amount": "30.00"}
    restored = await client.post(
        restore_url, headers=restore_headers, json=restore_body
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["amount_restored"] == "30.00"
    replay = await client.post(restore_url, headers=restore_headers, json=restore_body)
    assert replay.status_code == 200
    assert replay.headers["idempotent-replay"] == "true"

    refunded = await client.post(
        f"/api/v1/payments/transactions/{transaction_id}/refund",
        headers=authorization_headers(_USER_ONE, "refund-after-partial"),
    )
    assert refunded.status_code == 200
    assert refunded.json()["status"] == "REFUNDED"
    with session_factory() as session:
        credit = session.get(PromotionalCredit, credit_id)
        assert credit is not None
        assert credit.balance == Decimal("80.00")
        restores = session.scalars(select(CreditRestoreOperation)).all()
        assert len(restores) == 1


@pytest.mark.asyncio
async def test_idempotency_key_can_be_reused_after_configured_ttl(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    add_credit(session_factory, balance=Decimal("100.00"))
    headers = authorization_headers(_USER_ONE, "ttl-reuse")
    payload = authorization_payload(
        total_amount="50.00",
        promotional_credit_amount="50.00",
        token=None,
        method_type="PROMO_CREDIT",
    )
    first = await client.post(
        "/api/v1/payments/authorize", headers=headers, json=payload
    )
    assert first.status_code == 200
    first_id = first.json()["transaction_id"]
    with session_factory() as session:
        transaction = session.get(PaymentTransaction, UUID(first_id))
        assert transaction is not None
        transaction.idempotency_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()

    second = await client.post(
        "/api/v1/payments/authorize", headers=headers, json=payload
    )
    assert second.status_code == 200
    assert second.json()["transaction_id"] != first_id
    repeated = await client.post(
        "/api/v1/payments/authorize", headers=headers, json=payload
    )
    assert repeated.status_code == 200
    assert repeated.json()["transaction_id"] == second.json()["transaction_id"]


@pytest.mark.asyncio
async def test_authentication_and_user_id_must_match_token(
    client: AsyncClient,
) -> None:
    unauthenticated = await client.post("/api/v1/payments/quote", json=quote_payload())
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHORIZED"

    revoked = await client.post(
        "/api/v1/payments/quote",
        headers=auth_headers(_USER_ONE, _REVOKED_SESSION),
        json=quote_payload(),
    )
    assert revoked.status_code == 401

    mismatch = await client.post(
        "/api/v1/payments/authorize",
        headers=authorization_headers(_USER_ONE, "user-mismatch"),
        json=authorization_payload(user_id=_USER_TWO),
    )
    assert mismatch.status_code == 403
    assert mismatch.json()["error"]["code"] == "ACCESS_DENIED"


@pytest.mark.asyncio
async def test_saved_demo_cards_are_private_safe_and_usable_for_authorization(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    card = add_demo_card(
        session_factory, _USER_ONE, brand=CardBrand.AMEX, last_four="0005"
    )
    expired_card = add_demo_card(
        session_factory,
        _USER_ONE,
        last_four="9999",
        expiry_month=1,
        expiry_year=datetime.now(UTC).year - 1,
    )
    card_list = await client.get(
        "/api/v1/payments/cards", headers=auth_headers(_USER_ONE)
    )
    assert card_list.status_code == 200
    assert card_list.json() == [
        {
            "id": str(card.id),
            "cardholder_name": "DEMO CUSTOMER",
            "brand": "AMEX",
            "last_four": "0005",
            "expiry_month": 12,
            "expiry_year": datetime.now(UTC).year + 3,
        }
    ]
    assert "cvv" not in card_list.text.lower()
    assert "number" not in card_list.text.lower()
    assert (await client.get(
        "/api/v1/payments/cards", headers=auth_headers(_USER_TWO)
    )).json() == []

    payload = authorization_payload(
        total_amount="25.00",
        promotional_credit_amount="0.00",
        demo_card_id=card.id,
        method_type="MOCK_CARD",
    )
    authorized = await client.post(
        "/api/v1/payments/authorize",
        headers=authorization_headers(_USER_ONE, "amex-demo-card"),
        json=payload,
    )
    assert authorized.status_code == 200, authorized.text
    transaction_id = UUID(authorized.json()["transaction_id"])
    with session_factory() as session:
        transaction = session.get(PaymentTransaction, transaction_id)
        assert transaction is not None
        assert transaction.demo_card_id == card.id
        assert transaction.status == PaymentStatus.CAPTURED

    foreign_card_payload = authorization_payload(
        total_amount="25.00",
        promotional_credit_amount="0.00",
        demo_card_id=card.id,
        method_type="MOCK_CARD",
        user_id=_USER_TWO,
    )
    foreign_card = await client.post(
        "/api/v1/payments/authorize",
        headers=authorization_headers(_USER_TWO, "foreign-demo-card"),
        json=foreign_card_payload,
    )
    assert foreign_card.status_code == 422
    assert foreign_card.json()["error"]["code"] == "INVALID_PAYMENT_METHOD"

    expired_payload = authorization_payload(
        total_amount="25.00",
        promotional_credit_amount="0.00",
        demo_card_id=expired_card.id,
        method_type="MOCK_CARD",
    )
    expired_authorization = await client.post(
        "/api/v1/payments/authorize",
        headers=authorization_headers(_USER_ONE, "expired-demo-card"),
        json=expired_payload,
    )
    assert expired_authorization.status_code == 422
    assert expired_authorization.json()["error"]["code"] == "INVALID_PAYMENT_METHOD"


@pytest.mark.asyncio
async def test_authenticated_user_can_idempotently_provision_owned_demo_cards(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    first_response = await client.post(
        "/api/v1/payments/cards/demo", headers=auth_headers(_USER_ONE)
    )
    assert first_response.status_code == 200, first_response.text
    first_cards = first_response.json()
    assert len(first_cards) == 6
    assert {card["brand"] for card in first_cards} == {"VISA", "MASTERCARD", "AMEX"}
    assert all(
        set(card)
        == {
            "id",
            "cardholder_name",
            "brand",
            "last_four",
            "expiry_month",
            "expiry_year",
        }
        for card in first_cards
    )

    second_response = await client.post(
        "/api/v1/payments/cards/demo", headers=auth_headers(_USER_ONE)
    )
    assert [card["id"] for card in second_response.json()] == [
        card["id"] for card in first_cards
    ]
    assert (
        await client.get("/api/v1/payments/cards", headers=auth_headers(_USER_ONE))
    ).json() == first_cards

    other_user_response = await client.post(
        "/api/v1/payments/cards/demo", headers=auth_headers(_USER_TWO)
    )
    other_user_cards = other_user_response.json()
    assert len(other_user_cards) == 6
    assert {card["id"] for card in other_user_cards}.isdisjoint(
        card["id"] for card in first_cards
    )

    with session_factory() as session:
        owned_cards = session.scalars(
            select(DemoPaymentCard).where(
                DemoPaymentCard.user_id == _USER_ONE
            )
        ).all()
        assert len(owned_cards) == 6


def test_demo_payment_seed_is_idempotent_and_preserves_data(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.payment_service.app.db import seed

    logout_calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        seed,
        "_resolve_demo_identity",
        lambda: (_USER_ONE, "temporary-access", "temporary-refresh"),
    )
    monkeypatch.setattr(
        seed,
        "_revoke_demo_session",
        lambda access_token, refresh_token: logout_calls.append(
            (access_token, refresh_token)
        ),
    )
    monkeypatch.setattr(seed, "get_session_factory", lambda: session_factory)

    assert seed.main() == 0
    with session_factory() as session:
        welcome = session.scalar(
            select(PromotionalCredit).where(
                PromotionalCredit.user_id == _USER_ONE,
                PromotionalCredit.credit_code == "WELCOME50",
            )
        )
        assert welcome is not None
        welcome.balance = Decimal("30.00")
        session.commit()

    assert seed.main() == 0
    with session_factory() as session:
        credits = session.scalars(
            select(PromotionalCredit).where(PromotionalCredit.user_id == _USER_ONE)
        ).all()
        welcome = next(
            credit for credit in credits if credit.credit_code == "WELCOME50"
        )
        expired = next(
            credit for credit in credits if credit.credit_code == "EXPIRED10"
        )
        used_up = next(credit for credit in credits if credit.credit_code == "USEDUP5")
        cards = session.scalars(
            select(DemoPaymentCard).where(DemoPaymentCard.user_id == _USER_ONE)
        ).all()

    assert len(credits) == 3
    assert len(cards) == 6
    assert {card.brand for card in cards} == {
        CardBrand.VISA,
        CardBrand.MASTERCARD,
        CardBrand.AMEX,
    }
    assert all(
        sum(card.brand == brand for card in cards) == 2
        for brand in CardBrand
    )
    assert all(len(card.last_four) == 4 for card in cards)
    assert welcome.balance == Decimal("30.00")
    assert expired.status == PromotionalCreditStatus.EXPIRED
    assert used_up.status == PromotionalCreditStatus.USED_UP
    assert len(logout_calls) == 2
