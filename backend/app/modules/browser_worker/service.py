"""Open one profile per user and journey, then accept only cleared browser actions.

No page is fetched. Closing the session deletes the profile directory.
There is no cookie column.
"""

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.browser_session import BrowserSession
from app.models.user import User
from app.modules.audit.writer import append_audit
from app.modules.browser_worker.profiles import (
    assert_profile_clean,
    create_profile,
    default_profile_root,
    delete_profile,
    profile_directory,
)
from app.modules.common.errors import ResourceNotFound
from app.modules.identity.actors import actor_from_user
from app.modules.journeys.service import get_journey
from app.modules.registry.service import load_service_version
from app.security.access import Operation, assert_operation_allowed, assert_session_binding
from app.security.browser import ActionClearance, BrowserAction, assert_browser_action
from app.security.errors import PolicyDenied

_NOT_ALLOWED = "This service does not accept a browser session."


async def open_browser_session(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    profile_root: Path | None = None,
) -> BrowserSession:
    journey = await get_journey(session, user=user, journey_id=journey_id)
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.START_BROWSER)
    if journey.state not in {"draft", "submit_requested"}:
        raise PolicyDenied("journey_state_invalid", "That journey transition is not allowed.")
    if not journey.browser_accepted or not journey.destination_origin:
        raise PolicyDenied("browser_not_permitted", _NOT_ALLOWED)
    service_id, version = _split(journey.service_version)
    row = await load_service_version(session, service_id, version)
    if row.official_api_supported or not row.browser_permitted:
        raise PolicyDenied("browser_not_permitted", _NOT_ALLOWED)
    root = default_profile_root() if profile_root is None else profile_root
    already = await session.scalar(
        select(BrowserSession.id).where(
            BrowserSession.user_id == user.id,
            BrowserSession.journey_id == journey.id,
            BrowserSession.closed.is_(False),
        )
    )
    if already is not None:
        raise PolicyDenied(
            "browser_session_invalid",
            "A browser session is already open for this journey.",
        )
    session_id = uuid.uuid4()
    create_profile(root, session_id)
    opened = BrowserSession(
        id=session_id,
        user_id=user.id,
        journey_id=journey.id,
        origin=journey.destination_origin,
        closed=False,
        created_at=datetime.now(UTC),
    )
    session.add(opened)
    try:
        await session.flush()
        await append_audit(
            session,
            user_id=user.id,
            journey_id=journey.id,
            operation="browser_session_opened",
            details={"outcome": "opened", "origin": opened.origin},
        )
    except Exception:
        delete_profile(root, session_id)
        raise
    return opened


async def perform_browser_action(
    session: AsyncSession,
    *,
    user: User,
    browser_session_id: uuid.UUID,
    action: BrowserAction,
    target_url: str | None = None,
    field_id: str | None = None,
    input_type: str | None = None,
    target_id: str | None = None,
    profile_root: Path | None = None,
) -> ActionClearance:
    profile = await session.get(BrowserSession, browser_session_id)
    if profile is None or profile.user_id != user.id:
        raise ResourceNotFound()
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.START_BROWSER)
    if profile.closed:
        raise PolicyDenied("browser_session_invalid", "That browser session is closed.")
    root = default_profile_root() if profile_root is None else profile_root
    assert_profile_clean(profile_directory(root, profile.id))
    journey = await get_journey(session, user=user, journey_id=profile.journey_id)
    assert_session_binding(
        session_user_id=str(profile.user_id),
        session_journey_id=str(profile.journey_id),
        actor_user_id=str(user.id),
        journey_id=str(journey.id),
    )
    return assert_browser_action(
        action,
        pinned_origins=(profile.origin,),
        current_origin=profile.origin,
        target_url=target_url,
        field_id=field_id,
        input_type=input_type,
        target_id=target_id,
        user_consented=False,
        document_share_consented=False,
    )


async def close_browser_session(
    session: AsyncSession,
    *,
    user: User,
    browser_session_id: uuid.UUID,
    profile_root: Path | None = None,
) -> BrowserSession:
    profile = await session.get(BrowserSession, browser_session_id)
    if profile is None or profile.user_id != user.id:
        raise ResourceNotFound()
    if profile.closed:
        raise PolicyDenied("browser_session_invalid", "That browser session is closed.")
    root = default_profile_root() if profile_root is None else profile_root
    delete_profile(root, profile.id)
    profile.closed = True
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=profile.journey_id,
        operation="browser_session_closed",
        details={"outcome": "closed"},
    )
    return profile


def _split(value: str | None) -> tuple[str, str]:
    if not value or value.count("@") != 1:
        raise PolicyDenied("browser_not_permitted", _NOT_ALLOWED)
    service_id, version = value.split("@", 1)
    if not service_id or not version:
        raise PolicyDenied("browser_not_permitted", _NOT_ALLOWED)
    return service_id, version
