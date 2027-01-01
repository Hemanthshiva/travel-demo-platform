"""Predefined, read-only HTTP checks against configured API Gateway targets."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, cast

import httpx
from openapi_spec_validator import validate
from openapi_spec_validator.exceptions import OpenAPISpecValidatorError

from .config import EnvironmentProfile
from .schemas import CheckResult, CheckStatus, TestSuite

type JsonObject = dict[str, Any]
type Validator = Callable[[object], str | None]


def _object(value: object) -> JsonObject | None:
    if not isinstance(value, dict):
        return None
    return cast(JsonObject, value)


def _validate_health(value: object) -> str | None:
    data = _object(value)
    if data is None or data.get("status") not in ("alive", "ready"):
        return "Response did not match the expected health shape."
    if not isinstance(data.get("service"), str):
        return "Health response is missing a service name."
    return None


def _validate_airports(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Response was not a JSON object."
    if not isinstance(data.get("items"), list):
        return "Airport response is missing the items array."
    for field in ("page", "page_size", "total", "pages"):
        if type(data.get(field)) is not int:
            return f"Airport response is missing integer field '{field}'."
    return None


def _validate_bookings(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Response was not a JSON object."
    if not isinstance(data.get("items"), list):
        return "Booking response is missing the items array."
    for field in ("page", "page_size", "total", "pages"):
        if type(data.get(field)) is not int:
            return f"Booking response is missing integer field '{field}'."
    return None


def _validate_profile(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Response was not a JSON object."
    if not isinstance(data.get("preferred_currency"), str):
        return "Profile response is missing preferred_currency."
    if not isinstance(data.get("user_id"), str):
        return "Profile response is missing user_id."
    return None


def _validate_openapi(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "OpenAPI document was not a JSON object."
    try:
        validate(data)
    except OpenAPISpecValidatorError:
        return "OpenAPI document did not pass specification validation."
    return None


def _validate_user_response(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "User response was not a JSON object."
    for field in (
        "user_id",
        "preferred_currency",
        "preferred_language",
        "notification_opt_in",
    ):
        if field not in data:
            return f"User response is missing field '{field}'."
    return None


def _validate_airport_detail(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Airport detail response was not a JSON object."
    for field in ("code", "name", "city", "country", "timezone"):
        if field not in data:
            return f"Airport detail response is missing field '{field}'."
    return None


def _validate_booking_item_response(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Booking item response was not a JSON object."
    for field in (
        "item_type",
        "source_item_id",
        "display_name",
        "unit_price",
        "total_price",
        "currency",
    ):
        if field not in data:
            return f"Booking item response is missing field '{field}'."
    return None


def _validate_holiday_package(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Holiday package response was not a JSON object."
    for field in ("source_item_id", "name", "destination", "price", "currency"):
        if field not in data:
            return f"Holiday package response is missing field '{field}'."
    return None


def _validate_promotion(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Promotion response was not a JSON object."
    for field in ("code", "description"):
        if field not in data:
            return f"Promotion response is missing field '{field}'."
    return None


def _validate_booking_response(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Booking response was not a JSON object."
    for field in (
        "id",
        "booking_reference",
        "user_id",
        "booking_type",
        "status",
        "start_date",
        "total_amount",
        "currency",
        "items",
    ):
        if field not in data:
            return f"Booking response is missing field '{field}'."
    if not isinstance(data.get("items"), list):
        return "Booking response items is not a list."
    return None


def _validate_booking_page(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Booking page response was not a JSON object."
    if not isinstance(data.get("items"), list):
        return "Booking page response is missing items list."
    for field in ("page", "page_size", "total", "pages"):
        if type(data.get(field)) is not int:
            return f"Booking page response is missing integer field '{field}'."
    return None


def _validate_card_response(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Card response was not a JSON object."
    for field in (
        "id",
        "cardholder_name",
        "brand",
        "last_four",
        "expiry_month",
        "expiry_year",
    ):
        if field not in data:
            return f"Card response is missing field '{field}'."
    return None


def _validate_credit_response(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Credit response was not a JSON object."
    for field in ("id", "credit_code", "balance", "currency", "status"):
        if field not in data:
            return f"Credit response is missing field '{field}'."
    return None


def _validate_transaction_response(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Transaction response was not a JSON object."
    for field in (
        "transaction_id",
        "reference",
        "status",
        "amount_applied",
        "payment_method",
        "currency",
    ):
        if field not in data:
            return f"Transaction response is missing field '{field}'."
    return None


def _validate_transaction_page(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Transaction page response was not a JSON object."
    if not isinstance(data.get("items"), list):
        return "Transaction page response is missing items list."
    for field in ("page", "page_size", "total", "pages"):
        if type(data.get(field)) is not int:
            return f"Transaction page response is missing integer field '{field}'."
    return None


def _validate_flight_result(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Flight result was not a JSON object."
    for field in (
        "flight_number",
        "origin",
        "destination",
        "departure_time",
        "price",
        "currency",
    ):
        if field not in data:
            return f"Flight result is missing field '{field}'."
    return None


def _validate_hotel_result(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Hotel result was not a JSON object."
    for field in ("name", "city", "country", "lowest_nightly_price", "currency"):
        if field not in data:
            return f"Hotel result is missing field '{field}'."
    return None


def _validate_holiday_search_result(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Holiday search result was not a JSON object."
    for field in ("source_item_id", "name", "destination", "price", "currency"):
        if field not in data:
            return f"Holiday search result is missing field '{field}'."
    return None


def _validate_combined_search(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Combined search response was not a JSON object."
    for field in ("flights", "hotels", "bundles"):
        if not isinstance(data.get(field), list):
            return f"Combined search response is missing list field '{field}'."
    return None


def _validate_suggestions(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Suggestions response was not a JSON object."
    if not isinstance(data.get("items"), list):
        return "Suggestions response is missing items list."
    return None


def _validate_saved_search(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Saved search response was not a JSON object."
    for field in ("id", "user_id", "search_type", "display_name", "search_parameters"):
        if field not in data:
            return f"Saved search response is missing field '{field}'."
    return None


def _validate_saved_search_page(value: object) -> str | None:
    data = _object(value)
    if data is None:
        return "Saved search page response was not a JSON object."
    if not isinstance(data.get("items"), list):
        return "Saved search page response is missing items list."
    for field in ("page", "page_size", "total", "pages"):
        if type(data.get(field)) is not int:
            return f"Saved search page response is missing integer field '{field}'."
    return None


def _validate_page_response(value: object) -> str | None:
    """Generic validator for paginated list responses."""
    data = _object(value)
    if data is None:
        return "Page response was not a JSON object."
    if not isinstance(data.get("items"), list):
        return "Page response is missing items list."
    for field in ("page", "page_size", "total", "pages"):
        if type(data.get(field)) is not int:
            return f"Page response is missing integer field '{field}'."
    return None


async def _check(
    client: httpx.AsyncClient,
    *,
    name: str,
    path: str,
    validator: Validator,
    headers: dict[str, str] | None = None,
) -> CheckResult:
    started = time.perf_counter()
    try:
        response = await client.get(path, headers=headers)
    except httpx.TimeoutException:
        return CheckResult(
            name=name,
            status=CheckStatus.FAILED,
            message="Request timed out.",
            duration_ms=(time.perf_counter() - started) * 1000,
        )
    except httpx.RequestError as exc:
        return CheckResult(
            name=name,
            status=CheckStatus.FAILED,
            message=f"Request failed ({type(exc).__name__}).",
            duration_ms=(time.perf_counter() - started) * 1000,
        )

    if response.status_code != 200:
        return CheckResult(
            name=name,
            status=CheckStatus.FAILED,
            message="Unexpected HTTP status.",
            status_code=response.status_code,
            duration_ms=(time.perf_counter() - started) * 1000,
        )
    try:
        payload: object = response.json()
    except ValueError:
        return CheckResult(
            name=name,
            status=CheckStatus.FAILED,
            message="Response was not valid JSON.",
            status_code=response.status_code,
            duration_ms=(time.perf_counter() - started) * 1000,
        )
    validation_message = validator(payload)
    return CheckResult(
        name=name,
        status=(
            CheckStatus.FAILED if validation_message is not None else CheckStatus.PASSED
        ),
        message=validation_message or "Response matched the expected contract.",
        status_code=response.status_code,
        duration_ms=(time.perf_counter() - started) * 1000,
    )


async def run_suite(
    suite: TestSuite,
    profile: EnvironmentProfile,
    timeout_seconds: float,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[CheckResult]:
    """Run one named suite using safe GET requests only."""
    headers: dict[str, str] = {}
    if profile.bearer_token is not None:
        headers["Authorization"] = f"Bearer {profile.bearer_token.get_secret_value()}"

    async with httpx.AsyncClient(
        base_url=profile.normalized_base_url,
        timeout=httpx.Timeout(timeout_seconds),
        follow_redirects=False,
        transport=transport,
    ) as client:
        if suite is TestSuite.HEALTH:
            return [
                await _check(
                    client,
                    name="gateway-liveness",
                    path="/health/live",
                    validator=_validate_health,
                ),
                await _check(
                    client,
                    name="gateway-readiness",
                    path="/health/ready",
                    validator=_validate_health,
                ),
            ]
        if suite is TestSuite.CONTRACT:
            return [
                await _check(
                    client,
                    name="gateway-openapi",
                    path="/openapi.json",
                    validator=_validate_openapi,
                )
            ]
        if suite is TestSuite.CATALOG:
            return [
                await _check(
                    client,
                    name="catalog-airports",
                    path="/api/v1/airports?page=1&page_size=1",
                    validator=_validate_page_response,
                )
            ]
        if suite is TestSuite.CATALOG_DETAIL:
            return [
                await _check(
                    client,
                    name="catalog-airport-detail",
                    path="/api/v1/airports/LHR",
                    validator=_validate_airport_detail,
                ),
                await _check(
                    client,
                    name="catalog-booking-item-flight",
                    path="/api/v1/booking-items/FLIGHT/00000000-0000-0000-0000-000000000001?quantity=1",
                    validator=_validate_booking_item_response,
                ),
                await _check(
                    client,
                    name="catalog-holidays-featured",
                    path="/api/v1/holidays/featured?page=1&page_size=5",
                    validator=_validate_page_response,
                ),
                await _check(
                    client,
                    name="catalog-holidays-popular",
                    path="/api/v1/holidays/popular?page=1&page_size=5",
                    validator=_validate_page_response,
                ),
                await _check(
                    client,
                    name="catalog-promotions",
                    path="/api/v1/promotions?page=1&page_size=5",
                    validator=_validate_page_response,
                ),
            ]
        if suite is TestSuite.AUTHENTICATED:
            return [
                await _check(
                    client,
                    name="booking-list",
                    path="/api/v1/bookings?page=1&page_size=1",
                    validator=_validate_booking_page,
                    headers=headers,
                ),
                await _check(
                    client,
                    name="user-profile",
                    path="/api/v1/user/profile",
                    validator=_validate_user_response,
                    headers=headers,
                ),
            ]
        if suite is TestSuite.BOOKINGS:
            return [
                await _check(
                    client,
                    name="bookings-list",
                    path="/api/v1/bookings?page=1&page_size=1",
                    validator=_validate_booking_page,
                    headers=headers,
                ),
            ]
        if suite is TestSuite.PAYMENTS:
            return [
                await _check(
                    client,
                    name="payments-cards",
                    path="/api/v1/payments/cards",
                    validator=_validate_page_response,
                    headers=headers,
                ),
                await _check(
                    client,
                    name="payments-credits",
                    path="/api/v1/payments/credits",
                    validator=_validate_page_response,
                    headers=headers,
                ),
                await _check(
                    client,
                    name="payments-transactions",
                    path="/api/v1/payments/transactions?page=1&page_size=1",
                    validator=_validate_transaction_page,
                    headers=headers,
                ),
            ]
        if suite is TestSuite.SEARCH:
            return [
                await _check(
                    client,
                    name="search-flights",
                    path="/api/v1/search/flights?origin=LHR&destination=CDG&departure_date=2027-06-01&page_size=1",
                    validator=_validate_page_response,
                ),
                await _check(
                    client,
                    name="search-hotels",
                    path="/api/v1/search/hotels?destination=Paris&check_in=2027-06-01&check_out=2027-06-04&page_size=1",
                    validator=_validate_page_response,
                ),
                await _check(
                    client,
                    name="search-holidays",
                    path="/api/v1/search/holidays?destination=Paris&page_size=1",
                    validator=_validate_page_response,
                ),
                await _check(
                    client,
                    name="search-combined",
                    path="/api/v1/search/combined?origin=LHR&destination=CDG&departure_date=2027-06-01&return_date=2027-06-05&page_size=1",
                    validator=_validate_combined_search,
                ),
                await _check(
                    client,
                    name="search-suggestions",
                    path="/api/v1/search/suggestions?q=Par&limit=5",
                    validator=_validate_suggestions,
                ),
            ]
        if suite is TestSuite.USER:
            return [
                await _check(
                    client,
                    name="user-profile",
                    path="/api/v1/user/profile",
                    validator=_validate_user_response,
                    headers=headers,
                ),
                await _check(
                    client,
                    name="user-saved-searches",
                    path="/api/v1/user/saved-searches?page=1&page_size=1",
                    validator=_validate_saved_search_page,
                    headers=headers,
                ),
            ]
    raise ValueError(f"Unsupported test suite: {suite}")
