"""User Service API tests against an isolated SQLite database."""

from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import jwt
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient, MockTransport
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.user_service.app.clients.auth_service import AuthServiceClient
from services.user_service.app.clients.search_service import SearchServiceClient
from services.user_service.app.core.config import get_settings
from services.user_service.app.db.models import Base, SavedSearch, auth_users
from services.user_service.app.db.session import get_session
from services.user_service.app.main import app

_USER_ONE = UUID("11f0c37a-97bf-4e02-9e93-297ff6153001")
_USER_TWO = UUID("11f0c37a-97bf-4e02-9e93-297ff6153002")
_REVOKED_SESSION = UUID("11f0c37a-97bf-4e02-9e93-297ff6153099")


@pytest.fixture
def users() -> tuple[UUID, UUID]:
    return _USER_ONE, _USER_TWO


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
            insert(auth_users),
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
    monkeypatch.setenv("AUTH_JWT_SECRET_KEY", "user-service-test-secret-over-32-bytes")
    monkeypatch.setenv("AUTH_JWT_ISSUER", "travel-app-auth-service")
    monkeypatch.setenv("AUTH_JWT_AUDIENCE", "travel-app-api")
    get_settings.cache_clear()

    def override_session() -> Iterator[Session]:
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session

    async def introspection_handler(request: httpx.Request) -> httpx.Response:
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

    auth_http_client = AsyncClient(transport=MockTransport(introspection_handler))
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
        if hasattr(app.state, "search_service_client"):
            del app.state.search_service_client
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


def flight_criteria() -> dict[str, object]:
    departure_date = date.today() + timedelta(days=90)
    return {
        "origin": " lhr ",
        "destination": "cdg",
        "departure_date": departure_date.isoformat(),
        "travellers": 2,
    }


@pytest.mark.asyncio
async def test_profile_requires_auth_and_supports_partial_updates(
    client: AsyncClient, users: tuple[UUID, UUID]
) -> None:
    unauthenticated = await client.get("/api/v1/user/profile")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHORIZED"
    malformed = await client.get(
        "/api/v1/user/profile",
        headers={"Authorization": "Bearer not-a-signed-access-token"},
    )
    assert malformed.status_code == 401
    revoked = await client.get(
        "/api/v1/user/profile",
        headers=auth_headers(users[0], _REVOKED_SESSION),
    )
    assert revoked.status_code == 401

    headers = auth_headers(users[0])
    profile = await client.get("/api/v1/user/profile", headers=headers)
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert body["user_id"] == str(users[0])
    assert body["preferred_currency"] == "GBP"
    assert body["preferred_language"] == "en-GB"
    assert body["notification_opt_in"] is False
    assert body["created_at"].endswith(("Z", "+00:00"))
    assert body["updated_at"].endswith(("Z", "+00:00"))

    updated = await client.patch(
        "/api/v1/user/profile",
        headers=headers,
        json={"preferred_currency": "usd", "notification_opt_in": True},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["preferred_currency"] == "USD"
    assert updated.json()["preferred_language"] == "en-GB"
    assert updated.json()["notification_opt_in"] is True

    invalid = await client.patch(
        "/api/v1/user/profile", headers=headers, json={"preferred_currency": "US"}
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.asyncio
async def test_saved_search_create_validation_listing_and_owner_isolation(
    client: AsyncClient, users: tuple[UUID, UUID]
) -> None:
    headers = auth_headers(users[0])
    created = await client.post(
        "/api/v1/user/saved-searches",
        headers=headers,
        json={
            "display_name": "  Paris flights  ",
            "search_type": "FLIGHT",
            "search_parameters": flight_criteria(),
        },
    )
    assert created.status_code == 201, created.text
    saved = created.json()
    assert saved["user_id"] == str(users[0])
    assert saved["display_name"] == "Paris flights"
    assert saved["search_parameters"]["origin"] == "LHR"
    assert saved["search_parameters"]["destination"] == "CDG"

    invalid = await client.post(
        "/api/v1/user/saved-searches",
        headers=headers,
        json={
            "display_name": "Bad flight",
            "search_type": "FLIGHT",
            "search_parameters": {**flight_criteria(), "origin": "CDG"},
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"

    other_user_headers = auth_headers(users[1])
    hidden = await client.get(
        f"/api/v1/user/saved-searches/{saved['id']}", headers=other_user_headers
    )
    assert hidden.status_code == 403
    assert hidden.json()["error"]["code"] == "ACCESS_DENIED"
    denied_patch = await client.patch(
        f"/api/v1/user/saved-searches/{saved['id']}",
        headers=other_user_headers,
        json={"display_name": "Not yours"},
    )
    denied_run = await client.post(
        f"/api/v1/user/saved-searches/{saved['id']}/run",
        headers=other_user_headers,
    )
    assert denied_patch.status_code == 403
    assert denied_patch.json()["error"]["code"] == "ACCESS_DENIED"
    assert denied_run.status_code == 403
    assert denied_run.json()["error"]["code"] == "ACCESS_DENIED"

    second = await client.post(
        "/api/v1/user/saved-searches",
        headers=headers,
        json={
            "display_name": "Another flight",
            "search_type": "FLIGHT",
            "search_parameters": flight_criteria(),
        },
    )
    assert second.status_code == 201
    page = await client.get(
        "/api/v1/user/saved-searches?search_type=FLIGHT&page=1&page_size=1",
        headers=headers,
    )
    assert page.status_code == 200
    assert page.json()["total"] == 2
    assert page.json()["pages"] == 2
    assert len(page.json()["items"]) == 1


@pytest.mark.asyncio
async def test_saved_search_patch_delete_and_rerun_only_for_owner(
    client: AsyncClient, users: tuple[UUID, UUID]
) -> None:
    headers = auth_headers(users[0])
    response = await client.post(
        "/api/v1/user/saved-searches",
        headers=headers,
        json={
            "display_name": "Paris",
            "search_type": "FLIGHT",
            "search_parameters": flight_criteria(),
        },
    )
    assert response.status_code == 201, response.text
    saved_id = response.json()["id"]

    updated = await client.patch(
        f"/api/v1/user/saved-searches/{saved_id}",
        headers=headers,
        json={"display_name": "Summer Paris"},
    )
    assert updated.status_code == 200
    assert updated.json()["display_name"] == "Summer Paris"

    criteria_update = await client.patch(
        f"/api/v1/user/saved-searches/{saved_id}",
        headers=headers,
        json={"search_parameters": {**flight_criteria(), "destination": "JFK"}},
    )
    assert criteria_update.status_code == 200, criteria_update.text
    assert criteria_update.json()["search_parameters"]["destination"] == "JFK"

    invalid_update = await client.patch(
        f"/api/v1/user/saved-searches/{saved_id}",
        headers=headers,
        json={"search_parameters": {**flight_criteria(), "destination": "LHR"}},
    )
    assert invalid_update.status_code == 422
    assert "LHR" not in invalid_update.text

    async def search_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/search/flights"
        assert request.url.params["origin"] == "LHR"
        assert request.url.params["destination"] == "JFK"
        assert request.headers["x-correlation-id"]
        return httpx.Response(
            200,
            json={"items": [], "page": 1, "page_size": 20, "total": 0, "pages": 0},
        )

    upstream_client = AsyncClient(transport=MockTransport(search_handler))
    app.state.search_service_client = SearchServiceClient(
        "http://search-service:8000", upstream_client
    )
    rerun = await client.post(
        f"/api/v1/user/saved-searches/{saved_id}/run", headers=headers
    )
    await upstream_client.aclose()
    del app.state.search_service_client
    assert rerun.status_code == 200, rerun.text
    assert rerun.json()["items"] == []

    async def unavailable(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("search is down")

    unavailable_client = AsyncClient(transport=MockTransport(unavailable))
    app.state.search_service_client = SearchServiceClient(
        "http://search-service:8000", unavailable_client
    )
    failed_run = await client.post(
        f"/api/v1/user/saved-searches/{saved_id}/run", headers=headers
    )
    await unavailable_client.aclose()
    del app.state.search_service_client
    assert failed_run.status_code == 404
    assert failed_run.json()["error"]["code"] == "DEPENDENCY_UNAVAILABLE"

    other_user = await client.delete(
        f"/api/v1/user/saved-searches/{saved_id}",
        headers=auth_headers(users[1]),
    )
    assert other_user.status_code == 403
    assert other_user.json()["error"]["code"] == "ACCESS_DENIED"
    deleted = await client.delete(
        f"/api/v1/user/saved-searches/{saved_id}", headers=headers
    )
    assert deleted.status_code == 204
    missing = await client.get(
        f"/api/v1/user/saved-searches/{saved_id}", headers=headers
    )
    assert missing.status_code == 404


def test_search_criteria_normalization_and_enum_values() -> None:
    from services.user_service.app.db.models import SearchType
    from services.user_service.app.schemas.user import validate_search_parameters

    normalized = validate_search_parameters(
        SearchType.HOLIDAY,
        {
            "destination": " Spain ",
            "start_date": (date.today() + timedelta(days=100)).isoformat(),
            "travellers": 2,
            "flexible": True,
            "season_tag": "SUMMER",
        },
    )
    assert normalized["destination"] == "Spain"
    assert normalized["travellers"] == 2
    assert normalized["flexible"] is True
    assert normalized["season_tag"] == "summer"

    flight = validate_search_parameters(
        SearchType.FLIGHT,
        {
            "origin": "lhr",
            "destination": "cdg",
            "departure_date": (date.today() + timedelta(days=100)).isoformat(),
            "cabin_class": "business",
        },
    )
    assert flight["cabin_class"] == "BUSINESS"


@pytest.mark.asyncio
async def test_saved_holiday_rerun_preserves_flexible_criteria_and_ai_provenance(
    client: AsyncClient, users: tuple[UUID, UUID]
) -> None:
    headers = auth_headers(users[0])
    response = await client.post(
        "/api/v1/user/saved-searches",
        headers=headers,
        json={
            "display_name": "Flexible Kyoto",
            "search_type": "HOLIDAY",
            "search_parameters": {
                "destination": "Kyoto",
                "start_date": (date.today() + timedelta(days=120)).isoformat(),
                "flexible": True,
                "season_tag": "summer",
            },
        },
    )
    assert response.status_code == 201, response.text
    saved_id = response.json()["id"]

    async def search_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/search/holidays"
        assert request.url.params["flexible"] == "true"
        assert request.url.params["season_tag"] == "summer"
        return httpx.Response(
            200,
            json={
                "items": [],
                "page": 1,
                "page_size": 20,
                "total": 0,
                "pages": 0,
                "source": "groq",
                "recommendations": [
                    {
                        "destination": "Kyoto",
                        "title": "A spring garden journey",
                        "summary": "A fictional trip idea.",
                        "duration_days": 6,
                        "season_tag": "spring",
                        "highlights": ["Garden walks"],
                    }
                ],
            },
        )

    upstream_client = AsyncClient(transport=MockTransport(search_handler))
    app.state.search_service_client = SearchServiceClient(
        "http://search-service:8000", upstream_client
    )
    rerun = await client.post(
        f"/api/v1/user/saved-searches/{saved_id}/run", headers=headers
    )
    await upstream_client.aclose()
    del app.state.search_service_client

    assert rerun.status_code == 200, rerun.text
    assert rerun.json()["source"] == "groq"
    assert rerun.json()["recommendations"][0]["title"] == "A spring garden journey"


def test_seed_is_idempotent(
    session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    from services.user_service.app.db import seed

    logout_calls: list[tuple[str, str]] = []
    monkeypatch.setattr(
        seed,
        "_resolve_demo_user_id",
        lambda: (_USER_ONE, "test-access-token", "test-refresh-token"),
    )
    monkeypatch.setattr(
        seed,
        "_logout_demo_session",
        lambda access_token, refresh_token: logout_calls.append(
            (access_token, refresh_token)
        ),
    )
    monkeypatch.setattr(seed, "get_session_factory", lambda: session_factory)

    assert seed.main() == 0
    assert seed.main() == 0

    with session_factory() as session:
        searches = session.scalars(
            select(SavedSearch).where(SavedSearch.user_id == _USER_ONE)
        ).all()

    assert len(searches) == 3
    assert len({search.id for search in searches}) == 3
    assert len(logout_calls) == 2
