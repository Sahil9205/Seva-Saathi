"""Browser session routes. The body cannot carry cookies or a free-form script."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import current_user, get_db
from app.models.user import User
from app.modules.browser_worker.service import (
    close_browser_session,
    open_browser_session,
    perform_browser_action,
)
from app.security.browser import BrowserAction

router = APIRouter()


class OpenBrowserSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BrowserSessionResponse(BaseModel):
    browser_session_id: uuid.UUID
    origin: str
    closed: bool


class BrowserActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: BrowserAction
    target_url: str | None = None
    field_id: str | None = None
    input_type: str | None = None
    target_id: str | None = None


class BrowserActionResponse(BaseModel):
    action: str
    requires_redaction: bool


def _session_response(profile) -> BrowserSessionResponse:
    return BrowserSessionResponse(
        browser_session_id=profile.id,
        origin=profile.origin,
        closed=profile.closed,
    )


@router.post(
    "/api/v1/journeys/{journey_id}/browser-sessions",
    response_model=BrowserSessionResponse,
    status_code=201,
)
async def create_browser_session(
    journey_id: uuid.UUID,
    body: OpenBrowserSessionRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> BrowserSessionResponse:
    del body
    profile = await open_browser_session(
        session,
        user=user,
        journey_id=journey_id,
        profile_root=request.app.state.browser_profile_root,
    )
    return _session_response(profile)


@router.post(
    "/api/v1/browser-sessions/{browser_session_id}/actions",
    response_model=BrowserActionResponse,
)
async def act_in_browser_session(
    browser_session_id: uuid.UUID,
    body: BrowserActionRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> BrowserActionResponse:
    clearance = await perform_browser_action(
        session,
        user=user,
        browser_session_id=browser_session_id,
        action=body.action,
        target_url=body.target_url,
        field_id=body.field_id,
        input_type=body.input_type,
        target_id=body.target_id,
        profile_root=request.app.state.browser_profile_root,
    )
    return BrowserActionResponse(
        action=clearance.action.value,
        requires_redaction=clearance.requires_redaction,
    )


@router.post(
    "/api/v1/browser-sessions/{browser_session_id}/close",
    response_model=BrowserSessionResponse,
)
async def close_session(
    browser_session_id: uuid.UUID,
    body: OpenBrowserSessionRequest,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    session: Annotated[AsyncSession, Depends(get_db)],
) -> BrowserSessionResponse:
    del body
    profile = await close_browser_session(
        session,
        user=user,
        browser_session_id=browser_session_id,
        profile_root=request.app.state.browser_profile_root,
    )
    return _session_response(profile)
