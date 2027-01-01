"""Idempotently seed local-only customer and administrator accounts."""

import os
import sys

from sqlalchemy import select

from services.auth_service.app.core.security import hash_password
from services.auth_service.app.db.models import User, UserRole
from services.auth_service.app.db.session import get_session_factory

DEMO_USERS = (
    (
        "demo.customer@example.test",
        "Demo",
        "Customer",
        UserRole.CUSTOMER,
        "AUTH_DEMO_CUSTOMER_PASSWORD",
    ),
    (
        "demo.admin@example.test",
        "Demo",
        "Administrator",
        UserRole.ADMIN,
        "AUTH_DEMO_ADMIN_PASSWORD",
    ),
)


def main() -> int:
    """Upsert demo users using passwords supplied only through the environment."""
    credentials: list[tuple[str, str, str, UserRole, str]] = []
    for email, first_name, last_name, role, env_name in DEMO_USERS:
        password = os.environ.get(env_name, "")
        if len(password) < 12:
            print(
                f"Set {env_name} to a local password of at least 12 characters.",
                file=sys.stderr,
            )
            return 2
        credentials.append((email, first_name, last_name, role, password))

    with get_session_factory()() as session:
        for email, first_name, last_name, role, password in credentials:
            user = session.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, first_name=first_name, last_name=last_name)
                session.add(user)
            user.first_name = first_name
            user.last_name = last_name
            user.role = role
            user.is_active = True
            user.password_hash = hash_password(password)
        session.commit()
    print("Local demo customer and administrator users are ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
