"""Auth API tests using an isolated in-memory SQLite database."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
import pytest_asyncio
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.auth_service.app.api.dependencies import requires_role
from services.auth_service.app.core.config import get_settings
from services.auth_service.app.core.security import hash_refresh_token
from services.auth_service.app.db.models import Base, RefreshToken, User, UserRole
from services.auth_service.app.db.session import get_session
from services.auth_service.app.main import app


@pytest.fixture
def session_factory() -> Iterator[sessionmaker[Session]]:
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
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest_asyncio.fixture
async def client(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AsyncClient]:
    monkeypatch.setenv("AUTH_JWT_SECRET_KEY", "test-secret-key-with-at-least-32-bytes")
    get_settings.cache_clear()

    def override_session() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_register_and_login_return_safe_user_and_persist_only_hashes(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    registration = {
        "email": " Demo.Customer@example.test ",
        "password": "LocalOnlyPassword123!",
        "first_name": "Demo",
        "last_name": "Customer",
    }
    response = await client.post("/api/v1/auth/register", json=registration)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["email"] == "demo.customer@example.test"
    assert body["user"]["role"] == "CUSTOMER"
    assert "password_hash" not in body["user"]
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    with session_factory() as session:
        user = session.scalar(select(User))
        refresh_token = session.scalar(select(RefreshToken))
        assert user is not None
        assert user.password_hash != registration["password"]
        assert refresh_token is not None
        assert refresh_token.token_hash == hash_refresh_token(body["refresh_token"])
        assert refresh_token.token_hash != body["refresh_token"]

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": registration["email"], "password": registration["password"]},
    )
    assert login.status_code == 200
    assert login.json()["user"]["id"] == body["user"]["id"]


@pytest.mark.asyncio
async def test_registration_rejects_duplicate_email_and_invalid_input(
    client: AsyncClient,
) -> None:
    body = {
        "email": "duplicate@example.test",
        "password": "LocalOnlyPassword123!",
        "first_name": "Demo",
        "last_name": "User",
    }
    created = await client.post("/api/v1/auth/register", json=body)
    assert created.status_code == 201, created.text
    duplicate = await client.post("/api/v1/auth/register", json=body)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "CONFLICT"

    invalid = await client.post(
        "/api/v1/auth/register", json={**body, "password": "short"}
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"
    assert "input" not in str(invalid.json())


@pytest.mark.asyncio
async def test_login_rejects_invalid_and_inactive_users(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    registration = {
        "email": "inactive@example.test",
        "password": "LocalOnlyPassword123!",
        "first_name": "Demo",
        "last_name": "User",
    }
    await client.post("/api/v1/auth/register", json=registration)
    with session_factory() as session:
        user = session.scalar(select(User))
        assert user is not None
        user.is_active = False
        session.commit()

    for password in ("wrong-password", registration["password"]):
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": registration["email"], "password": password},
        )
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHORIZED"


@pytest.mark.asyncio
async def test_refresh_rotates_tokens_and_reuse_revokes_active_tokens(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    registration = {
        "email": "rotate@example.test",
        "password": "LocalOnlyPassword123!",
        "first_name": "Demo",
        "last_name": "User",
    }
    original = (await client.post("/api/v1/auth/register", json=registration)).json()
    rotated = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": original["refresh_token"]}
    )
    assert rotated.status_code == 200
    current = rotated.json()
    assert current["refresh_token"] != original["refresh_token"]
    assert current["access_token"] != original["access_token"]

    with session_factory() as session:
        old_record = session.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_refresh_token(original["refresh_token"])
            )
        )
        new_record = session.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == hash_refresh_token(current["refresh_token"])
            )
        )
        assert old_record is not None and old_record.revoked_at is not None
        assert new_record is not None
        assert old_record.replaced_by_token_id == new_record.id

    replay = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": original["refresh_token"]}
    )
    assert replay.status_code == 401
    newest_use = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": current["refresh_token"]}
    )
    assert newest_use.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_refresh_token_even_after_access_expiry(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    registration = {
        "email": "logout@example.test",
        "password": "LocalOnlyPassword123!",
        "first_name": "Demo",
        "last_name": "User",
    }
    tokens = (await client.post("/api/v1/auth/register", json=registration)).json()
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    auth_headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    profile = await client.get("/api/v1/auth/me", headers=auth_headers)
    assert profile.status_code == 200
    assert profile.json()["email"] == registration["email"]
    assert "password_hash" not in profile.json()
    validation = await client.get("/api/v1/auth/token/introspect", headers=auth_headers)
    assert validation.status_code == 200
    assert validation.json()["user_id"] == tokens["user"]["id"]

    logout = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert logout.status_code == 200
    revoked_access = await client.get("/api/v1/auth/me", headers=auth_headers)
    assert revoked_access.status_code == 401
    with session_factory() as session:
        record = session.scalar(select(RefreshToken))
        assert record is not None and record.revoked_at is not None
    assert (
        await client.post(
            "/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
        )
    ).status_code == 401


@pytest.mark.asyncio
async def test_role_dependency_and_expired_access_token(
    client: AsyncClient, session_factory: sessionmaker[Session]
) -> None:
    with session_factory() as session:
        customer = User(
            email="role@example.test",
            password_hash="not-used-in-test",
            first_name="Role",
            last_name="Test",
            role=UserRole.CUSTOMER,
            is_active=True,
        )
        session.add(customer)
        session.flush()
        refresh_session = RefreshToken(
            user_id=customer.id,
            token_hash=hash_refresh_token("role-test-refresh-token"),
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        session.add(refresh_session)
        session.commit()
        user_id = customer.id
        session_id = refresh_session.id

    @app.get("/test-admin", dependencies=[Depends(requires_role("ADMIN"))])
    def admin_only() -> dict[str, str]:
        return {"ok": "yes"}

    settings = get_settings()
    token = jwt.encode(
        {
            "sub": str(user_id),
            "role": "CUSTOMER",
            "jti": str(uuid4()),
            "sid": str(session_id),
            "iat": datetime.now(UTC),
            "exp": datetime.now(UTC) + timedelta(minutes=1),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "type": "access",
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    denied = await client.get(
        "/test-admin", headers={"Authorization": f"Bearer {token}"}
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "FORBIDDEN"

    expired_token = jwt.encode(
        {
            "sub": str(user_id),
            "role": "CUSTOMER",
            "jti": str(uuid4()),
            "sid": str(session_id),
            "iat": datetime.now(UTC) - timedelta(minutes=2),
            "exp": datetime.now(UTC) - timedelta(minutes=1),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
            "type": "access",
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm="HS256",
    )
    expired = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert expired.status_code == 401
