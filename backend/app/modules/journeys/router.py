"""Journey routes. Official context is not accepted from the client."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_db
from app.models.user import User
from app.modules.journeys.schemas import CreateJourneyRequest, JourneyResponse, journey_response
from app.modules.journeys.service import create_draft, get_journey

router = APIRouter()


@router.post("/api/v1/journeys", response_model=JourneyResponse, status_code=201)
async def create_journey(
    body: CreateJourneyRequest,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> JourneyResponse:
    del body
    journey = await create_draft(session, user)
    return journey_response(journey)


@router.get("/api/v1/journeys/{journey_id}", response_model=JourneyResponse)
async def read_journey(
    journey_id: uuid.UUID,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> JourneyResponse:
    journey = await get_journey(session, user=user, journey_id=journey_id)
    return journey_response(journey)
