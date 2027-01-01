"""Profile and saved-search business operations."""

from math import ceil
from uuid import UUID

from sqlalchemy.orm import Session

from ..db.models import SavedSearch, SearchType, UserProfile
from ..repositories import profile_repo, saved_search_repo
from ..schemas.user import (
    ProfileUpdate,
    SavedSearchCreate,
    SavedSearchUpdate,
    validate_search_parameters,
)


class OwnedResourceNotFound(Exception):
    """Raised when a requested saved-search ID does not exist."""


class OwnedResourceForbidden(Exception):
    """Raised when a saved search exists but belongs to another user."""


def get_or_create_profile(user_id: UUID, session: Session) -> UserProfile:
    """Get the current user's profile, creating default preferences if needed."""
    profile = profile_repo.get_profile(session, user_id)
    if profile is None:
        return profile_repo.add_profile(session, UserProfile(user_id=user_id))
    return profile


def update_profile(
    user_id: UUID, changes: ProfileUpdate, session: Session
) -> UserProfile:
    """Apply only the explicitly supplied profile preferences."""
    profile = get_or_create_profile(user_id, session)
    for field, value in changes.model_dump(exclude_unset=True).items():
        setattr(profile, field, value)
    return profile_repo.save_profile(session, profile)


def create_saved_search(
    user_id: UUID, request: SavedSearchCreate, session: Session
) -> SavedSearch:
    """Validate criteria and persist a saved search for its authenticated owner."""
    parameters = validate_search_parameters(
        request.search_type, request.search_parameters
    )
    return saved_search_repo.create_saved_search(
        session,
        user_id,
        request.search_type,
        request.display_name,
        parameters,
    )


def list_saved_searches(
    user_id: UUID,
    session: Session,
    search_type: SearchType | None,
    page: int,
    page_size: int,
) -> tuple[list[SavedSearch], int]:
    """Return one owner's saved searches and the filtered total count."""
    return saved_search_repo.list_for_user(
        session, user_id, search_type, page, page_size
    )


def get_saved_search(
    user_id: UUID, saved_search_id: UUID, session: Session
) -> SavedSearch:
    """Find a saved search and distinguish missing from non-owned records."""
    search = saved_search_repo.get_by_id(session, saved_search_id)
    if search is None:
        raise OwnedResourceNotFound
    if search.user_id != user_id:
        raise OwnedResourceForbidden
    return search


def update_saved_search(
    user_id: UUID,
    saved_search_id: UUID,
    changes: SavedSearchUpdate,
    session: Session,
) -> SavedSearch:
    """Update a saved search after applying its new criteria schema."""
    search = get_saved_search(user_id, saved_search_id, session)
    fields = changes.model_dump(exclude_unset=True)
    search_type = fields.get("search_type", search.search_type)
    parameters = fields.get("search_parameters", search.search_parameters)
    if not isinstance(search_type, SearchType):
        search_type = SearchType(search_type)
    if not isinstance(parameters, dict):
        raise ValueError("search_parameters must be an object")
    normalized_parameters: dict[str, object] | None = None
    if "search_type" in fields or "search_parameters" in fields:
        normalized_parameters = validate_search_parameters(search_type, parameters)
    if normalized_parameters is not None:
        search.search_type = search_type
        search.search_parameters = normalized_parameters
    if "display_name" in fields:
        display_name = fields["display_name"]
        if not isinstance(display_name, str):
            raise ValueError("display_name must not be empty")
        search.display_name = display_name
    return saved_search_repo.save_saved_search(session, search)


def delete_saved_search(user_id: UUID, saved_search_id: UUID, session: Session) -> None:
    """Delete one owned saved search."""
    search = get_saved_search(user_id, saved_search_id, session)
    saved_search_repo.delete_saved_search(session, search)


def page_count(total: int, page_size: int) -> int:
    """Return the number of pages for a collection result."""
    return ceil(total / page_size) if total else 0
