import uuid

import pytest

from app.models.user import User
from app.modules.common.errors import ResourceNotFound
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.service import register
from app.modules.journeys.service import attach_official_context, create_draft, get_journey
from app.security.errors import PolicyDenied

HASHER = PasswordHasher(rounds=1_000)
PINNED = ("https://edistrict.delhigovt.nic.in",)


async def _user(db_session, login: str) -> User:
    result = await register(
        db_session,
        login_id=login,
        password="a-long-password",
        hasher=HASHER,
    )
    return result.user


async def test_owner_can_read_a_draft_and_another_user_cannot(db_session) -> None:
    owner = await _user(db_session, "owner@example.com")
    other = await _user(db_session, "other@example.com")
    journey = await create_draft(db_session, owner)
    found = await get_journey(db_session, user=owner, journey_id=journey.id)
    assert found.user_id == owner.id
    with pytest.raises(ResourceNotFound):
        await get_journey(db_session, user=other, journey_id=journey.id)
    with pytest.raises(ResourceNotFound):
        await get_journey(db_session, user=owner, journey_id=uuid.uuid4())


async def test_official_context_must_use_a_pinned_origin(db_session) -> None:
    owner = await _user(db_session, "owner@example.com")
    journey = await create_draft(db_session, owner)
    with pytest.raises(PolicyDenied):
        await attach_official_context(
            db_session,
            user=owner,
            journey_id=journey.id,
            service_version="income-v1",
            destination_origin="https://evil.example",
            connector_id="delhi-api",
            fee_inr=0,
            application_payload_hash="abc123",
            document_ids=("doc-1",),
            consent_text_version="consent-v1",
            pinned_origins=PINNED,
        )
    saved = await attach_official_context(
        db_session,
        user=owner,
        journey_id=journey.id,
        service_version="income-v1",
        destination_origin="https://edistrict.delhigovt.nic.in/form",
        connector_id="delhi-api",
        fee_inr=0,
        application_payload_hash="abc123",
        document_ids=("doc-1",),
        consent_text_version="consent-v1",
        pinned_origins=PINNED,
    )
    assert saved.destination_origin == "https://edistrict.delhigovt.nic.in"
    assert saved.fee_inr == 0
