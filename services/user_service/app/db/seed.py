"""Idempotently seed a few searches for the demo customer via Auth's API."""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

import httpx
from sqlalchemy import select

from ..core.config import get_settings
from ..schemas.user import validate_search_parameters
from .models import SavedSearch, SearchType
from .session import get_session_factory


def _demo_searches() -> tuple[tuple[str, SearchType, dict[str, object]], ...]:
    start = datetime.now(UTC).date() + timedelta(days=120)
    return (
        (
            "london-paris-flights",
            SearchType.FLIGHT,
            {
                "origin": "LHR",
                "destination": "CDG",
                "departure_date": start.isoformat(),
                "travellers": 2,
            },
        ),
        (
            "barcelona-hotel",
            SearchType.HOTEL,
            {
                "destination": "Barcelona",
                "check_in": start.isoformat(),
                "check_out": (start + timedelta(days=5)).isoformat(),
                "rooms": 1,
                "guests": 2,
            },
        ),
        (
            "spain-holiday",
            SearchType.HOLIDAY,
            {
                "destination": "Spain",
                "start_date": start.isoformat(),
                "travellers": 2,
            },
        ),
    )


def _resolve_demo_user_id() -> tuple[UUID, str, str] | None:
    settings = get_settings()
    email = os.environ.get("AUTH_DEMO_CUSTOMER_EMAIL", "demo.customer@example.test")
    password = os.environ.get("AUTH_DEMO_CUSTOMER_PASSWORD", "")
    if not password:
        print(
            "Set AUTH_DEMO_CUSTOMER_PASSWORD to the local demo customer's password.",
            file=sys.stderr,
        )
        return None

    try:
        response = httpx.post(
            f"{settings.auth_base_url.rstrip('/')}/api/v1/auth/login",
            json={"email": email, "password": password},
            timeout=10.0,
        )
        if response.status_code != 200:
            print(
                "Auth Service could not authenticate the demo customer.",
                file=sys.stderr,
            )
            return None
        body = response.json()
        return UUID(body["user"]["id"]), body["access_token"], body["refresh_token"]
    except httpx.RequestError, ValueError, KeyError, TypeError:
        print(
            "Auth Service is not available to resolve the demo user.", file=sys.stderr
        )
        return None


def main() -> int:
    """Upsert the same three demo searches on every invocation."""
    identity = _resolve_demo_user_id()
    if identity is None:
        return 2
    user_id, access_token, refresh_token = identity
    searches = _demo_searches()
    try:
        with get_session_factory()() as session:
            for slug, search_type, raw_parameters in searches:
                saved_search_id = uuid5(
                    NAMESPACE_URL, f"travel-app:saved-search:{user_id}:{slug}"
                )
                parameters = validate_search_parameters(search_type, raw_parameters)
                saved_search = session.scalar(
                    select(SavedSearch).where(SavedSearch.id == saved_search_id)
                )
                if saved_search is None:
                    saved_search = SavedSearch(
                        id=saved_search_id,
                        user_id=user_id,
                        search_type=search_type,
                        display_name=slug.replace("-", " ").title(),
                        search_parameters=parameters,
                    )
                    session.add(saved_search)
                else:
                    saved_search.search_type = search_type
                    saved_search.display_name = slug.replace("-", " ").title()
                    saved_search.search_parameters = parameters
            session.commit()
    except Exception:
        print("User Service could not seed demo saved searches.", file=sys.stderr)
        _logout_demo_session(access_token, refresh_token)
        return 1
    _logout_demo_session(access_token, refresh_token)
    print("Upserted 3 example saved searches for the demo customer.")
    return 0


def _logout_demo_session(access_token: str, refresh_token: str) -> None:
    """Revoke the temporary refresh token without exposing either token."""
    settings = get_settings()
    try:
        _ = httpx.post(
            f"{settings.auth_base_url.rstrip('/')}/api/v1/auth/logout",
            headers={"Authorization": f"Bearer {access_token}"},
            json={"refresh_token": refresh_token},
            timeout=10.0,
        )
    except httpx.RequestError:
        return


if __name__ == "__main__":
    raise SystemExit(main())
