"""Persistence operations for saved searches."""

from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db.models import SavedSearch, SearchType


def create_saved_search(
    session: Session,
    user_id: UUID,
    search_type: SearchType,
    display_name: str,
    search_parameters: dict[str, object],
) -> SavedSearch:
    """Insert one normalized saved search."""
    record = SavedSearch(
        id=uuid4(),
        user_id=user_id,
        search_type=search_type,
        display_name=display_name,
        search_parameters=search_parameters,
    )
    session.add(record)
    session.commit()
    session.refresh(record)
    return record


def list_for_user(
    session: Session,
    user_id: UUID,
    search_type: SearchType | None,
    page: int,
    page_size: int,
) -> tuple[list[SavedSearch], int]:
    """Return the user's page and its total count."""
    conditions = [SavedSearch.user_id == user_id]
    if search_type is not None:
        conditions.append(SavedSearch.search_type == search_type)
    total_result = session.scalar(
        select(func.count()).select_from(SavedSearch).where(*conditions)
    )
    total = 0 if total_result is None else total_result
    statement = (
        select(SavedSearch)
        .where(*conditions)
        .order_by(SavedSearch.created_at.desc(), SavedSearch.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(session.scalars(statement)), total


def get_by_id(session: Session, saved_search_id: UUID) -> SavedSearch | None:
    """Find a saved search by its public identifier."""
    return session.scalar(select(SavedSearch).where(SavedSearch.id == saved_search_id))


def save_saved_search(session: Session, record: SavedSearch) -> SavedSearch:
    """Persist changes to a saved-search record."""
    session.commit()
    session.refresh(record)
    return record


def delete_saved_search(session: Session, record: SavedSearch) -> None:
    """Remove a saved-search record."""
    session.delete(record)
    session.commit()
