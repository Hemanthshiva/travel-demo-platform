"""Tests for authenticated API test run creation and result polling."""

import asyncio

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import AnyHttpUrl, SecretStr, TypeAdapter

from api_testing.checks import run_suite
from api_testing.config import EnvironmentProfile, Settings
from api_testing.main import create_app
from api_testing.schemas import (
    CheckResult,
    CheckStatus,
    EnvironmentName,
)
from api_testing.schemas import (
    TestSuite as SuiteName,
)

RUNNER_TOKEN = "local-test-runner-token"
URL_ADAPTER = TypeAdapter(AnyHttpUrl)


def test_settings_only_advertise_configured_profiles() -> None:
    settings = Settings(
        runner_api_token=SecretStr(RUNNER_TOKEN),
        dev_base_url=URL_ADAPTER.validate_python("https://dev.example.test"),
    )

    profiles = settings.environments()

    assert set(profiles) == {EnvironmentName.LOCAL, EnvironmentName.DEV}
    assert profiles[EnvironmentName.DEV].normalized_base_url == (
        "https://dev.example.test"
    )
    assert "staging" not in {profile.name.value for profile in profiles.values()}


@pytest.mark.asyncio
async def test_run_api_requires_runner_token() -> None:
    application = create_app(Settings(runner_api_token=SecretStr(RUNNER_TOKEN)))
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://testserver"
    ) as client:
        response = await client.post(
            "/api/v1/runs",
            json={"environment": "local", "suites": ["health"]},
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_run_api_creates_pollable_run_without_echoing_secrets() -> None:
    seen: list[tuple[SuiteName, EnvironmentProfile, float]] = []

    async def fake_suite_runner(
        suite: SuiteName, profile: EnvironmentProfile, timeout: float
    ) -> list[CheckResult]:
        seen.append((suite, profile, timeout))
        return [
            CheckResult(
                name="fake-check",
                status=CheckStatus.PASSED,
                message="Response matched the expected contract.",
                status_code=200,
                duration_ms=1.0,
            )
        ]

    settings = Settings(
        runner_api_token=SecretStr(RUNNER_TOKEN),
        local_bearer_token=SecretStr("never-return-this-token"),
    )
    application = create_app(settings, suite_runner=fake_suite_runner)
    run_manager = application.state.run_manager
    headers = {"X-API-Testing-Token": RUNNER_TOKEN}
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://testserver"
    ) as client:
        created = await client.post(
            "/api/v1/runs",
            headers=headers,
            json={"environment": "local", "suites": ["health"]},
        )
        assert created.status_code == 202
        run_id = created.json()["run_id"]

        for _ in range(20):
            result = await client.get(f"/api/v1/runs/{run_id}", headers=headers)
            if result.json()["status"] in {"completed", "failed"}:
                break
            await asyncio.sleep(0)
        else:
            pytest.fail("Test run did not complete.")

    assert result.json()["status"] == "completed"
    assert result.json()["results"][0]["status"] == "passed"
    assert "never-return-this-token" not in result.text
    assert seen[0][0] is SuiteName.HEALTH
    assert seen[0][1].normalized_base_url == "http://localhost:8000"
    await run_manager.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "suite",
    [
        SuiteName.AUTHENTICATED,
        SuiteName.BOOKINGS,
        SuiteName.PAYMENTS,
        SuiteName.USER,
    ],
)
async def test_protected_suites_require_operator_configured_token(
    suite: SuiteName,
) -> None:
    application = create_app(Settings(runner_api_token=SecretStr(RUNNER_TOKEN)))
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://testserver"
    ) as client:
        response = await client.post(
            "/api/v1/runs",
            headers={"X-API-Testing-Token": RUNNER_TOKEN},
            json={"environment": "local", "suites": [suite.value]},
        )

    assert response.status_code == 409
    assert "configured by the operator" in response.json()["detail"]
    await application.state.run_manager.close()


@pytest.mark.asyncio
async def test_run_request_rejects_caller_supplied_targets_and_duplicate_suites() -> (
    None
):
    application = create_app(Settings(runner_api_token=SecretStr(RUNNER_TOKEN)))
    headers = {"X-API-Testing-Token": RUNNER_TOKEN}
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://testserver"
    ) as client:
        target = await client.post(
            "/api/v1/runs",
            headers=headers,
            json={
                "environment": "local",
                "suites": ["health"],
                "base_url": "http://169.254.169.254",
            },
        )
        duplicate = await client.post(
            "/api/v1/runs",
            headers=headers,
            json={"environment": "local", "suites": ["health", "health"]},
        )

    assert target.status_code == 422
    assert duplicate.status_code == 422
    await application.state.run_manager.close()


@pytest.mark.asyncio
async def test_unknown_run_id_is_not_found() -> None:
    application = create_app(Settings(runner_api_token=SecretStr(RUNNER_TOKEN)))
    async with AsyncClient(
        transport=ASGITransport(app=application), base_url="http://testserver"
    ) as client:
        response = await client.get(
            "/api/v1/runs/00000000-0000-0000-0000-000000000000",
            headers={"X-API-Testing-Token": RUNNER_TOKEN},
        )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_checks_only_send_allowlisted_read_only_requests() -> None:
    requests: list[tuple[str, str, str | None]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(
            (
                request.method,
                request.url.path,
                request.headers.get("authorization"),
            )
        )
        if request.url.path == "/health/live":
            return httpx.Response(200, json={"status": "alive", "service": "gateway"})
        return httpx.Response(200, json={"status": "ready", "service": "gateway"})

    transport = httpx.MockTransport(handler)
    profile = EnvironmentProfile(
        name=EnvironmentName.LOCAL,
        base_url=URL_ADAPTER.validate_python("http://gateway.example.test"),
        bearer_token=SecretStr("upstream-test-token"),
    )
    results = await run_suite(SuiteName.HEALTH, profile, 1.0, transport=transport)

    assert [result.status for result in results] == [
        CheckStatus.PASSED,
        CheckStatus.PASSED,
    ]
    assert requests == [
        ("GET", "/health/live", None),
        ("GET", "/health/ready", None),
    ]


@pytest.mark.asyncio
async def test_authenticated_suite_sends_only_configured_bearer_token() -> None:
    seen: list[tuple[str, str, str | None]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                request.headers.get("authorization"),
            )
        )
        if request.url.path.endswith("/profile"):
            return httpx.Response(
                200,
                json={
                    "user_id": "user-123",
                    "preferred_currency": "USD",
                    "preferred_language": "en-GB",
                    "notification_opt_in": False,
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-01T00:00:00Z",
                },
            )
        return httpx.Response(
            200,
            json={"items": [], "page": 1, "page_size": 1, "total": 0, "pages": 0},
        )

    profile = EnvironmentProfile(
        name=EnvironmentName.LOCAL,
        base_url=URL_ADAPTER.validate_python("http://gateway.example.test"),
        bearer_token=SecretStr("upstream-test-token"),
    )
    results = await run_suite(
        SuiteName.AUTHENTICATED,
        profile,
        1.0,
        transport=httpx.MockTransport(handler),
    )

    assert [result.status for result in results] == [
        CheckStatus.PASSED,
        CheckStatus.PASSED,
    ]
    assert seen == [
        ("GET", "/api/v1/bookings", "Bearer upstream-test-token"),
        ("GET", "/api/v1/user/profile", "Bearer upstream-test-token"),
    ]


@pytest.mark.asyncio
async def test_catalog_detail_suite_validates_all_endpoints() -> None:
    seen: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        path = request.url.path
        if path == "/api/v1/airports/LHR":
            return httpx.Response(
                200,
                json={
                    "code": "LHR",
                    "name": "London Heathrow",
                    "city": "London",
                    "country": "United Kingdom",
                    "timezone": "Europe/London",
                },
            )
        if path == "/api/v1/booking-items/FLIGHT/00000000-0000-0000-0000-000000000001":
            return httpx.Response(
                200,
                json={
                    "item_type": "FLIGHT",
                    "source_item_id": "00000000-0000-0000-0000-000000000001",
                    "display_name": "Demo Flight",
                    "unit_price": "520.00",
                    "total_price": "520.00",
                    "currency": "GBP",
                },
            )
        if path.startswith("/api/v1/holidays/featured"):
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 5,
                    "total": 0,
                    "pages": 0,
                },
            )
        if path.startswith("/api/v1/holidays/popular"):
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 5,
                    "total": 0,
                    "pages": 0,
                },
            )
        if path.startswith("/api/v1/promotions"):
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 5,
                    "total": 0,
                    "pages": 0,
                },
            )
        return httpx.Response(404, json={"detail": "not found"})

    profile = EnvironmentProfile(
        name=EnvironmentName.LOCAL,
        base_url=URL_ADAPTER.validate_python("http://gateway.example.test"),
    )
    results = await run_suite(
        SuiteName.CATALOG_DETAIL,
        profile,
        1.0,
        transport=httpx.MockTransport(handler),
    )

    assert [result.status for result in results] == [
        CheckStatus.PASSED,
        CheckStatus.PASSED,
        CheckStatus.PASSED,
        CheckStatus.PASSED,
        CheckStatus.PASSED,
    ]
    assert ("GET", "/api/v1/airports/LHR") in seen
    assert ("GET", "/api/v1/promotions") in seen


@pytest.mark.asyncio
async def test_bookings_suite_only_reads_booking_list() -> None:
    seen: list[tuple[str, str, str | None]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (request.method, request.url.path, request.headers.get("authorization"))
        )
        if request.url.path == "/api/v1/bookings":
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 1,
                    "total": 0,
                    "pages": 0,
                },
            )
        return httpx.Response(404, json={"detail": "not found"})

    profile = EnvironmentProfile(
        name=EnvironmentName.LOCAL,
        base_url=URL_ADAPTER.validate_python("http://gateway.example.test"),
        bearer_token=SecretStr("upstream-test-token"),
    )
    results = await run_suite(
        SuiteName.BOOKINGS,
        profile,
        1.0,
        transport=httpx.MockTransport(handler),
    )

    assert [result.status for result in results] == [CheckStatus.PASSED]
    assert seen == [
        ("GET", "/api/v1/bookings", "Bearer upstream-test-token"),
    ]


@pytest.mark.asyncio
async def test_payments_suite_validates_all_endpoints() -> None:
    seen: list[tuple[str, str, str | None]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (request.method, request.url.path, request.headers.get("authorization"))
        )
        path = request.url.path
        if path == "/api/v1/payments/cards":
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 1,
                    "total": 0,
                    "pages": 0,
                },
            )
        if path == "/api/v1/payments/credits":
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 1,
                    "total": 0,
                    "pages": 0,
                },
            )
        if path == "/api/v1/payments/transactions":
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 1,
                    "total": 0,
                    "pages": 0,
                },
            )
        return httpx.Response(404, json={"detail": "not found"})

    profile = EnvironmentProfile(
        name=EnvironmentName.LOCAL,
        base_url=URL_ADAPTER.validate_python("http://gateway.example.test"),
        bearer_token=SecretStr("upstream-test-token"),
    )
    results = await run_suite(
        SuiteName.PAYMENTS,
        profile,
        1.0,
        transport=httpx.MockTransport(handler),
    )

    assert [result.status for result in results] == [
        CheckStatus.PASSED,
        CheckStatus.PASSED,
        CheckStatus.PASSED,
    ]
    assert ("GET", "/api/v1/payments/cards", "Bearer upstream-test-token") in seen
    assert ("GET", "/api/v1/payments/credits", "Bearer upstream-test-token") in seen
    assert (
        "GET",
        "/api/v1/payments/transactions",
        "Bearer upstream-test-token",
    ) in seen
    assert all(method == "GET" for method, _, _ in seen)


@pytest.mark.asyncio
async def test_search_suite_validates_all_endpoints() -> None:
    seen: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path))
        path = request.url.path
        if path == "/api/v1/search/flights":
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 1,
                    "total": 0,
                    "pages": 0,
                },
            )
        if path == "/api/v1/search/hotels":
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 1,
                    "total": 0,
                    "pages": 0,
                },
            )
        if path == "/api/v1/search/holidays":
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 1,
                    "total": 0,
                    "pages": 0,
                },
            )
        if path == "/api/v1/search/combined":
            return httpx.Response(
                200,
                json={
                    "flights": [],
                    "hotels": [],
                    "bundles": [],
                },
            )
        if path == "/api/v1/search/suggestions":
            return httpx.Response(
                200,
                json={"items": [], "page": 1, "page_size": 1, "total": 0, "pages": 0},
            )
        return httpx.Response(404, json={"detail": "not found"})

    profile = EnvironmentProfile(
        name=EnvironmentName.LOCAL,
        base_url=URL_ADAPTER.validate_python("http://gateway.example.test"),
    )
    results = await run_suite(
        SuiteName.SEARCH,
        profile,
        1.0,
        transport=httpx.MockTransport(handler),
    )

    assert [result.status for result in results] == [
        CheckStatus.PASSED,
        CheckStatus.PASSED,
        CheckStatus.PASSED,
        CheckStatus.PASSED,
        CheckStatus.PASSED,
    ]
    assert ("GET", "/api/v1/search/flights") in seen
    assert ("GET", "/api/v1/search/combined") in seen
    assert ("GET", "/api/v1/search/suggestions") in seen


@pytest.mark.asyncio
async def test_user_suite_validates_profile_and_saved_searches() -> None:
    seen: list[tuple[str, str, str | None]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (request.method, request.url.path, request.headers.get("authorization"))
        )
        path = request.url.path
        if path == "/api/v1/user/profile":
            return httpx.Response(
                200,
                json={
                    "user_id": "user-123",
                    "preferred_currency": "GBP",
                    "preferred_language": "en-GB",
                    "notification_opt_in": False,
                    "created_at": "2026-01-01T00:00:00Z",
                    "updated_at": "2026-01-01T00:00:00Z",
                },
            )
        if path == "/api/v1/user/saved-searches":
            return httpx.Response(
                200,
                json={
                    "items": [],
                    "page": 1,
                    "page_size": 1,
                    "total": 0,
                    "pages": 0,
                },
            )
        return httpx.Response(404, json={"detail": "not found"})

    profile = EnvironmentProfile(
        name=EnvironmentName.LOCAL,
        base_url=URL_ADAPTER.validate_python("http://gateway.example.test"),
        bearer_token=SecretStr("upstream-test-token"),
    )
    results = await run_suite(
        SuiteName.USER,
        profile,
        1.0,
        transport=httpx.MockTransport(handler),
    )

    assert [result.status for result in results] == [
        CheckStatus.PASSED,
        CheckStatus.PASSED,
    ]
    assert ("GET", "/api/v1/user/profile", "Bearer upstream-test-token") in seen
    assert (
        "GET",
        "/api/v1/user/saved-searches",
        "Bearer upstream-test-token",
    ) in seen
