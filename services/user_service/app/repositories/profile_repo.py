"""Persistence operations for User Service profiles."""

from uuid import UUID

from sqlalchemy.orm import Session

from ..db.models import UserProfile


def get_profile(session: Session, user_id: UUID) -> UserProfile | None:
    """Find a profile by its Auth-owned user ID."""
    return session.get(UserProfile, user_id)


def add_profile(session: Session, profile: UserProfile) -> UserProfile:
    """Persist a newly initialized user profile."""
    session.add(profile)
    session.commit()
    session.refresh(profile)
    return profile


def save_profile(session: Session, profile: UserProfile) -> UserProfile:
    """Persist changes to an existing profile."""
    session.commit()
    session.refresh(profile)
    return profile
