"""Record and consume consent from the journey row, not from client-supplied fees."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consent import ConsentRecord
from app.models.journey import Journey
from app.models.user import User
from app.modules.audit.writer import append_audit
from app.modules.common.errors import ResourceNotFound
from app.modules.identity.actors import actor_from_user
from app.modules.journeys.service import get_journey
from app.security.access import Operation, assert_operation_allowed
from app.security.consent import assert_consent_usable, consent_binding_hash
from app.security.errors import PolicyDenied


async def record_consent(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
) -> ConsentRecord:
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.SUBMIT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    _require_context(journey)
    binding = _hash_for(user, journey)
    existing = await session.scalar(
        select(ConsentRecord).where(
            ConsentRecord.journey_id == journey.id,
            ConsentRecord.consumed.is_(False),
            ConsentRecord.consent_status == "active",
        )
    )
    if existing is not None:
        raise PolicyDenied("consent_not_usable", "A consent is already active for this journey.")
    record = ConsentRecord(
        user_id=user.id,
        journey_id=journey.id,
        binding_hash=binding,
        consent_status="active",
        consumed=False,
        operation="submit",
        created_at=datetime.now(UTC),
    )
    session.add(record)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="consent_recorded",
        details={"outcome": "recorded", "payload_hash": binding},
    )
    return record


async def consume_consent(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
) -> ConsentRecord:
    """Single-use gate the future submit path must call. No HTTP route."""
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.SUBMIT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    record = await session.scalar(
        select(ConsentRecord)
        .where(
            ConsentRecord.journey_id == journey.id,
            ConsentRecord.user_id == user.id,
        )
        .order_by(ConsentRecord.created_at.desc())
    )
    if record is None:
        raise ResourceNotFound()
    current = _hash_for(user, journey)
    assert_consent_usable(
        consent_status=record.consent_status,
        binding_hash=record.binding_hash,
        current_hash=current,
        consumed=record.consumed,
    )
    record.consumed = True
    record.consent_status = "consumed"
    record.consumed_at = datetime.now(UTC)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="consent_consumed",
        details={"outcome": "consumed", "payload_hash": record.binding_hash},
    )
    return record


def _require_context(journey: Journey) -> None:
    required = (
        journey.service_version,
        journey.destination_origin,
        journey.connector_id,
        journey.application_payload_hash,
        journey.consent_text_version,
    )
    if not all(required):
        raise PolicyDenied("consent_invalid", "The application is not ready for consent.")


def _hash_for(user: User, journey: Journey) -> str:
    return consent_binding_hash(
        user_id=str(user.id),
        journey_id=str(journey.id),
        application_id=str(journey.id),
        service_version=journey.service_version,
        operation="submit",
        destination_origin=journey.destination_origin,
        connector_id=journey.connector_id,
        fee_inr=journey.fee_inr,
        application_payload_hash=journey.application_payload_hash,
        document_ids=tuple(journey.document_ids or ()),
        consent_text_version=journey.consent_text_version,
    )
