"""Authenticated profile and saved-search endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.exc import IntegrityError

from ..clients.search_service import (
    SearchServiceClient,
    SearchServiceResponseError,
    SearchServiceUnavailable,
)
from ..db.models import SearchType
from ..schemas.search_results import SearchResults
from ..schemas.user import (
    ProfileResponse,
    ProfileUpdate,
    SavedSearchCreate,
    SavedSearchPage,
    SavedSearchResponse,
    SavedSearchUpdate,
)
from ..services.user_data import (
    OwnedResourceForbidden,
    OwnedResourceNotFound,
    create_saved_search,
    delete_saved_search,
    get_or_create_profile,
    get_saved_search,
    list_saved_searches,
    page_count,
    update_profile,
    update_saved_search,
)
from .dependencies import SessionDependency, get_current_user_id

router = APIRouter(prefix="/api/v1/user", tags=["user"])
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=404,
        detail={"code": "NOT_FOUND", "message": "The saved search was not found."},
    )


def _access_denied() -> HTTPException:
    return HTTPException(
        status_code=403,
        detail={
            "code": "ACCESS_DENIED",
            "message": "Access to this saved search is denied.",
        },
    )


@router.get("/profile", response_model=ProfileResponse)
def read_profile(user_id: CurrentUserId, session: SessionDependency) -> ProfileResponse:
    """Return the current user's preferences, creating defaults on first read."""
    profile = get_or_create_profile(user_id, session)
    return ProfileResponse.model_validate(profile)


@router.patch("/profile", response_model=ProfileResponse)
def patch_profile(
    changes: ProfileUpdate, user_id: CurrentUserId, session: SessionDependency
) -> ProfileResponse:
    """Update only the current user's explicitly supplied preferences."""
    profile = update_profile(user_id, changes, session)
    return ProfileResponse.model_validate(profile)


@router.post(
    "/saved-searches",
    response_model=SavedSearchResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_saved_search(
    request: SavedSearchCreate,
    user_id: CurrentUserId,
    session: SessionDependency,
) -> SavedSearchResponse:
    """Validate and save a search under the authenticated owner."""
    try:
        search = create_saved_search(user_id, request, session)
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail={
                "code": "CONFLICT",
                "message": "The saved search could not be created.",
            },
        ) from None
    return SavedSearchResponse.model_validate(search)


@router.get("/saved-searches", response_model=SavedSearchPage)
def get_saved_searches(
    user_id: CurrentUserId,
    session: SessionDependency,
    search_type: SearchType | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> SavedSearchPage:
    """List only the current user's saved searches with optional filtering."""
    searches, total = list_saved_searches(
        user_id, session, search_type, page, page_size
    )
    return SavedSearchPage(
        items=[SavedSearchResponse.model_validate(search) for search in searches],
        page=page,
        page_size=page_size,
        total=total,
        pages=page_count(total, page_size),
    )


@router.get("/saved-searches/{saved_search_id}", response_model=SavedSearchResponse)
def read_saved_search(
    saved_search_id: UUID, user_id: CurrentUserId, session: SessionDependency
) -> SavedSearchResponse:
    """Retrieve one owned saved search."""
    try:
        search = get_saved_search(user_id, saved_search_id, session)
    except OwnedResourceNotFound:
        raise _not_found() from None
    except OwnedResourceForbidden:
        raise _access_denied() from None
    return SavedSearchResponse.model_validate(search)


@router.patch("/saved-searches/{saved_search_id}", response_model=SavedSearchResponse)
def patch_saved_search(
    saved_search_id: UUID,
    changes: SavedSearchUpdate,
    user_id: CurrentUserId,
    session: SessionDependency,
) -> SavedSearchResponse:
    """Rename or edit an owned search and revalidate changed criteria."""
    try:
        search = update_saved_search(user_id, saved_search_id, changes, session)
    except OwnedResourceNotFound:
        raise _not_found() from None
    except OwnedResourceForbidden:
        raise _access_denied() from None
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "The saved-search criteria are invalid.",
            },
        ) from None
    return SavedSearchResponse.model_validate(search)


@router.delete(
    "/saved-searches/{saved_search_id}", status_code=status.HTTP_204_NO_CONTENT
)
def remove_saved_search(
    saved_search_id: UUID, user_id: CurrentUserId, session: SessionDependency
) -> Response:
    """Delete an owned saved search."""
    try:
        delete_saved_search(user_id, saved_search_id, session)
    except OwnedResourceNotFound:
        raise _not_found() from None
    except OwnedResourceForbidden:
        raise _access_denied() from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/saved-searches/{saved_search_id}/run", response_model=SearchResults)
async def run_saved_search(
    saved_search_id: UUID,
    user_id: CurrentUserId,
    session: SessionDependency,
    request: Request,
) -> SearchResults:
    """Execute an owned saved search through the typed Search Service client."""
    try:
        search = get_saved_search(user_id, saved_search_id, session)
    except OwnedResourceNotFound:
        raise _not_found() from None
    except OwnedResourceForbidden:
        raise _access_denied() from None

    client: SearchServiceClient = request.app.state.search_service_client
    try:
        return await client.run_search(
            search.search_type,
            search.search_parameters,
            request.state.correlation_id,
        )
    except SearchServiceUnavailable:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "DEPENDENCY_UNAVAILABLE",
                "message": "The search service is not available.",
            },
        ) from None
    except SearchServiceResponseError:
        raise HTTPException(
            status_code=502,
            detail={
                "code": "DEPENDENCY_UNAVAILABLE",
                "message": "The search service returned an invalid response.",
            },
        ) from None
