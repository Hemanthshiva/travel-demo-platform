"""Idempotently provision demo promotional credits through Auth's API."""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import httpx
from sqlalchemy import select

from ..core.config import get_settings
from ..services.payment_processing import ensure_user_demo_cards
from .models import (
    PromotionalCredit,
    PromotionalCreditStatus,
)
from .session import get_session_factory


def _resolve_demo_identity() -> tuple[UUID, str, str] | None:
    """Authenticate the configured demo customer without reading Auth tables."""
    settings = get_settings()
    email = os.environ.get("AUTH_DEMO_CUSTOMER_EMAIL", "demo.customer@example.test")
    password = os.environ.get("AUTH_DEMO_CUSTOMER_PASSWORD", "")
    if not password:
        print(
            "Set AUTH_DEMO_CUSTOMER_PASSWORD to the demo customer's password.",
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


def _revoke_demo_session(access_token: str, refresh_token: str) -> None:
    """Revoke the temporary demo session without exposing either token."""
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


def main() -> int:
    """Create deterministic active, expired, and used-up demo credit examples."""
    identity = _resolve_demo_identity()
    if identity is None:
        return 2
    user_id, access_token, refresh_token = identity
    now = datetime.now(UTC)
    definitions = (
        (
            "WELCOME50",
            Decimal("50.00"),
            now + timedelta(days=365),
            PromotionalCreditStatus.ACTIVE,
        ),
        (
            "EXPIRED10",
            Decimal("10.00"),
            now - timedelta(days=1),
            PromotionalCreditStatus.EXPIRED,
        ),
        (
            "USEDUP5",
            Decimal("0.00"),
            now + timedelta(days=365),
            PromotionalCreditStatus.USED_UP,
        ),
    )
    try:
        with get_session_factory()() as session:
            for code, balance, expiration, status in definitions:
                credit = session.scalar(
                    select(PromotionalCredit).where(
                        PromotionalCredit.user_id == user_id,
                        PromotionalCredit.credit_code == code,
                    )
                )
                if credit is None:
                    session.add(
                        PromotionalCredit(
                            user_id=user_id,
                            credit_code=code,
                            balance=balance,
                            currency="GBP",
                            expires_at=expiration,
                            status=status,
                        )
                    )
            _ = ensure_user_demo_cards(session, user_id)
            session.commit()
    except Exception:
        print(
            "Payment Service could not seed demo promotional credits.", file=sys.stderr
        )
        _revoke_demo_session(access_token, refresh_token)
        return 1
    _revoke_demo_session(access_token, refresh_token)
    print("Ensured demo credits and six safe demo cards for the demo customer.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
