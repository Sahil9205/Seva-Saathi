"""Insert one audit event. The builder rejects personal values before the insert."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditEvent
from app.security.audit import build_audit_event


async def append_audit(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    journey_id: uuid.UUID | None,
    operation: str,
    details: dict,
) -> AuditEvent:
    checked = build_audit_event(
        user_id=str(user_id),
        journey_id=None if journey_id is None else str(journey_id),
        operation=operation,
        details=details,
    )
    event = AuditEvent(
        user_id=user_id,
        journey_id=journey_id,
        operation=checked["operation"],
        details=checked["details"],
        created_at=datetime.now(UTC),
    )
    session.add(event)
    await session.flush()
    return event
