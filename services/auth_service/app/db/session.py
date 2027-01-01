"""SQLAlchemy engine, sessions, and FastAPI dependency."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from services.auth_service.app.core.config import get_settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create the service's SQLAlchemy engine from runtime settings."""
    database_url = get_settings().database_url
    options: dict[str, object] = {"pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
        if database_url in {"sqlite://", "sqlite:///:memory:"}:
            options["poolclass"] = StaticPool
    return create_engine(database_url, **options)


def get_session_factory() -> sessionmaker[Session]:
    """Create a session factory bound to the service engine."""
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """Yield a request-scoped database session."""
    with get_session_factory()() as session:
        yield session
