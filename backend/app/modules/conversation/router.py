"""Conversation route. The response is the server sentence, not a model draft."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_db
from app.models.user import User
from app.modules.conversation.service import explain_journey

router = APIRouter()


class ConversationResponse(BaseModel):
    spoken: str
    state: str
    display_name: str | None
    jurisdiction: str | None
    fee_inr: int | None
    submission_reference: str | None


@router.get("/api/v1/journeys/{journey_id}/conversation", response_model=ConversationResponse)
async def read_conversation(
    journey_id: uuid.UUID,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
    language: Annotated[str, Query()] = "en",
) -> ConversationResponse:
    card = await explain_journey(
        session,
        user=user,
        journey_id=journey_id,
        today=datetime.now(UTC).date(),
        language=language,
    )
    return ConversationResponse(
        spoken=card.spoken,
        state=card.state,
        display_name=card.display_name,
        jurisdiction=card.jurisdiction,
        fee_inr=card.fee_inr,
        submission_reference=card.submission_reference,
    )
