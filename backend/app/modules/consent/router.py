"""Consent route. The citizen confirms the context already stored on the journey."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_db
from app.models.user import User
from app.modules.consent.schemas import ConsentRequest, ConsentResponse
from app.modules.consent.service import record_consent

router = APIRouter()


@router.post(
    "/api/v1/journeys/{journey_id}/consent",
    response_model=ConsentResponse,
    status_code=201,
)
async def give_consent(
    journey_id: uuid.UUID,
    body: ConsentRequest,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> ConsentResponse:
    del body
    record = await record_consent(session, user=user, journey_id=journey_id)
    return ConsentResponse(
        consent_id=record.id,
        binding_hash=record.binding_hash,
        consent_status=record.consent_status,
    )
