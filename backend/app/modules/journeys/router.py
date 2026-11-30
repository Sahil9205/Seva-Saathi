"""Journey routes. Official context and submission evidence are not accepted here."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_db
from app.models.user import User
from app.modules.jobs.service import enqueue_submit_job
from app.modules.journeys.machine import accept_browser, bind_application, request_submit
from app.modules.journeys.schemas import (
    ApplicationRequest,
    BrowserAcceptanceRequest,
    CreateJourneyRequest,
    JourneyResponse,
    SubmitRequest,
    journey_response,
)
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


@router.post("/api/v1/journeys/{journey_id}/application", response_model=JourneyResponse)
async def save_application(
    journey_id: uuid.UUID,
    body: ApplicationRequest,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> JourneyResponse:
    journey = await bind_application(
        session,
        user=user,
        journey_id=journey_id,
        answers=body.answers,
        document_ids=body.document_ids,
        consent_text_version=body.consent_text_version,
    )
    return journey_response(journey)


@router.post("/api/v1/journeys/{journey_id}/submit", response_model=JourneyResponse)
async def submit_journey(
    journey_id: uuid.UUID,
    body: SubmitRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> JourneyResponse:
    del body
    journey = await request_submit(
        session,
        user=user,
        journey_id=journey_id,
        today=datetime.now(UTC).date(),
    )
    secret = request.app.state.settings.job_signing_secret.get_secret_value()
    await enqueue_submit_job(session, user=user, journey=journey, secret=secret)
    return journey_response(journey)


@router.post("/api/v1/journeys/{journey_id}/browser-acceptance", response_model=JourneyResponse)
async def accept_browser_session(
    journey_id: uuid.UUID,
    body: BrowserAcceptanceRequest,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> JourneyResponse:
    del body
    journey = await accept_browser(session, user=user, journey_id=journey_id)
    return journey_response(journey)
