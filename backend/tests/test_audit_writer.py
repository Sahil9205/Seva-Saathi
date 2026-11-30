import uuid
from datetime import UTC, datetime

import pytest

from app.modules.audit.writer import append_audit
from app.security.errors import PolicyDenied


async def test_audit_writer_rejects_personal_values_and_later_edits(db_session) -> None:
    event = await append_audit(
        db_session,
        user_id=uuid.uuid4(),
        journey_id=None,
        operation="account_registered",
        details={"outcome": "registered"},
    )
    assert event.created_at <= datetime.now(UTC)
    with pytest.raises(PolicyDenied):
        await append_audit(
            db_session,
            user_id=uuid.uuid4(),
            journey_id=None,
            operation="account_registered",
            details={"document_text": "page"},
        )
    event.operation = "tampered"
    with pytest.raises(PolicyDenied) as denied:
        await db_session.flush()
    assert denied.value.code == "audit_immutable"
    await db_session.rollback()


async def test_audit_rows_cannot_be_deleted(db_session) -> None:
    event = await append_audit(
        db_session,
        user_id=uuid.uuid4(),
        journey_id=None,
        operation="journey_created",
        details={"outcome": "created"},
    )
    await db_session.delete(event)
    with pytest.raises(PolicyDenied):
        await db_session.flush()
