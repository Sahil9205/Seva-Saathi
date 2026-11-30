"""Catalogue and journey selection. Verification is not an HTTP route."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_db
from app.models.user import User
from app.modules.journeys.schemas import JourneyResponse, journey_response
from app.modules.journeys.service import get_journey
from app.modules.registry.schemas import SelectServiceRequest, ServiceListResponse
from app.modules.registry.service import list_submittable, select_service_for_journey

router = APIRouter()


@router.get("/api/v1/services", response_model=ServiceListResponse)
async def read_services(
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ServiceListResponse:
    today = datetime.now(UTC).date()
    return ServiceListResponse(services=await list_submittable(session, today))


@router.post("/api/v1/journeys/{journey_id}/service", response_model=JourneyResponse)
async def choose_service(
    journey_id: uuid.UUID,
    body: SelectServiceRequest,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> JourneyResponse:
    today = datetime.now(UTC).date()
    await select_service_for_journey(
        session,
        user=user,
        journey_id=journey_id,
        service_id=body.service_id,
        version=body.version,
        today=today,
    )
    journey = await get_journey(session, user=user, journey_id=journey_id)
    return journey_response(journey)
