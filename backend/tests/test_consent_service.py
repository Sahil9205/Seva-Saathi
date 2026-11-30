from datetime import UTC, datetime

import pytest

from app.models.user import User
from app.modules.consent.service import consume_consent, record_consent
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.service import register
from app.modules.journeys.service import attach_official_context, create_draft
from app.security.errors import PolicyDenied

HASHER = PasswordHasher(rounds=1_000)
PINNED = ("https://edistrict.delhigovt.nic.in",)


async def _verified_journey(db_session):
    result = await register(
        db_session,
        login_id="owner@example.com",
        password="a-long-password",
        hasher=HASHER,
    )
    user = await db_session.get(User, result.user.id)
    assert user is not None
    user.identity_verified = True
    user.updated_at = datetime.now(UTC)
    journey = await create_draft(db_session, user)
    await attach_official_context(
        db_session,
        user=user,
        journey_id=journey.id,
        service_version="income-v1",
        destination_origin="https://edistrict.delhigovt.nic.in/form",
        connector_id="delhi-api",
        fee_inr=15,
        application_payload_hash="abc123",
        document_ids=("doc-1",),
        consent_text_version="consent-v1",
        pinned_origins=PINNED,
    )
    return user, journey


async def test_unverified_user_cannot_record_consent(db_session) -> None:
    result = await register(
        db_session,
        login_id="owner@example.com",
        password="a-long-password",
        hasher=HASHER,
    )
    journey = await create_draft(db_session, result.user)
    with pytest.raises(PolicyDenied) as denied:
        await record_consent(db_session, user=result.user, journey_id=journey.id)
    assert denied.value.code == "verified_sign_in_required"


async def test_consent_is_single_use_and_the_hash_cannot_change(db_session) -> None:
    user, journey = await _verified_journey(db_session)
    user_id = user.id
    journey_id = journey.id
    record = await record_consent(db_session, user=user, journey_id=journey_id)
    await db_session.commit()
    with pytest.raises(PolicyDenied):
        await record_consent(db_session, user=user, journey_id=journey_id)
    record.binding_hash = "f" * 64
    with pytest.raises(PolicyDenied) as frozen:
        await db_session.flush()
    assert frozen.value.code == "consent_immutable"
    await db_session.rollback()
    user = await db_session.get(User, user_id)
    assert user is not None
    consumed = await consume_consent(db_session, user=user, journey_id=journey_id)
    assert consumed.consumed is True
    with pytest.raises(PolicyDenied):
        await consume_consent(db_session, user=user, journey_id=journey_id)
