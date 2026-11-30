"""Journey drafts and the server-owned official context."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import bind_actor
from app.models.journey import Journey
from app.models.user import User
from app.modules.audit.writer import append_audit
from app.modules.common.errors import ResourceNotFound
from app.modules.identity.actors import actor_from_user
from app.security.access import Operation, assert_operation_allowed, assert_owner
from app.security.consent import consent_binding_hash
from app.security.errors import PolicyDenied
from app.security.origins import assert_pinned_https_origin


async def create_draft(session: AsyncSession, user: User) -> Journey:
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.DRAFT)
    await bind_actor(session, actor.user_id or "")
    now = datetime.now(UTC)
    journey = Journey(
        user_id=user.id,
        created_at=now,
        updated_at=now,
        state="draft",
        document_ids=[],
        browser_accepted=False,
    )
    session.add(journey)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="journey_created",
        details={"outcome": "created"},
    )
    return journey


async def get_journey(session: AsyncSession, *, user: User, journey_id: uuid.UUID) -> Journey:
    actor = actor_from_user(user)
    await bind_actor(session, actor.user_id or "")
    journey = await session.get(Journey, journey_id)
    if journey is None:
        raise ResourceNotFound()
    try:
        assert_owner(resource_user_id=str(journey.user_id), actor_user_id=str(user.id))
    except PolicyDenied as exc:
        if exc.code == "not_owner":
            raise ResourceNotFound() from exc
        raise
    return journey


async def attach_official_context(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    service_version: str,
    destination_origin: str,
    connector_id: str,
    fee_inr: int | None,
    application_payload_hash: str,
    document_ids: Sequence[str],
    consent_text_version: str,
    pinned_origins: Sequence[str],
) -> Journey:
    """Store context the registry selected. This function has no HTTP route."""
    journey = await get_journey(session, user=user, journey_id=journey_id)
    origin = assert_pinned_https_origin(destination_origin, pinned_origins)
    consent_binding_hash(
        user_id=str(user.id),
        journey_id=str(journey.id),
        application_id=str(journey.id),
        service_version=service_version,
        operation="submit",
        destination_origin=origin,
        connector_id=connector_id,
        fee_inr=fee_inr,
        application_payload_hash=application_payload_hash,
        document_ids=document_ids,
        consent_text_version=consent_text_version,
    )
    journey.service_version = service_version
    journey.destination_origin = origin
    journey.connector_id = connector_id
    journey.fee_inr = fee_inr
    journey.application_payload_hash = application_payload_hash
    journey.document_ids = list(document_ids)
    journey.consent_text_version = consent_text_version
    journey.updated_at = datetime.now(UTC)
    await session.flush()
    return journey
