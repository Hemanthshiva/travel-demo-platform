"""Authenticated chat assistant endpoint scoped to the caller's bookings."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from ..schemas.chat import ChatRequest, ChatResponse
from ..services.chat_service import answer
from .dependencies import SessionDependency, get_current_user_id

router = APIRouter(prefix="/api/v1/chat", tags=["chat"])
CurrentUserId = Annotated[UUID, Depends(get_current_user_id)]


@router.post("", response_model=ChatResponse)
def post_chat(
    session: SessionDependency,
    user_id: CurrentUserId,
    payload: ChatRequest,
) -> ChatResponse:
    """Answer a chat message using only the authenticated user's bookings."""
    return answer(session, user_id, payload.message)
