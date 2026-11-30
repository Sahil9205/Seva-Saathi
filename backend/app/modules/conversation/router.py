"""Conversation route. The response is the server sentence, not a model draft."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_db
from app.models.user import User
from app.modules.conversation.service import explain_journey, hear_transcript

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


class HeardRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transcript: str
    language: str = "hi"


class HeardResponse(ConversationResponse):
    heard: str
    acted: bool
    listener: str
    speaker: str


@router.post("/api/v1/journeys/{journey_id}/heard", response_model=HeardResponse)
async def hear_journey(
    journey_id: uuid.UUID,
    body: HeardRequest,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> HeardResponse:
    turn = await hear_transcript(
        session,
        user=user,
        journey_id=journey_id,
        today=datetime.now(UTC).date(),
        transcript=body.transcript,
        language=body.language,
    )
    card = turn.card
    return HeardResponse(
        heard=turn.heard,
        acted=turn.acted,
        listener=turn.listener,
        speaker=turn.speaker,
        spoken=card.spoken,
        state=card.state,
        display_name=card.display_name,
        jurisdiction=card.jurisdiction,
        fee_inr=card.fee_inr,
        submission_reference=card.submission_reference,
    )
