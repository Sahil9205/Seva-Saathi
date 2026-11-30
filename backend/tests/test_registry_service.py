from datetime import UTC, date, datetime, timedelta

import pytest

from app.models.user import User
from app.modules.common.errors import ResourceNotFound, ServiceVersionAlreadyRegistered
from app.modules.consent.service import record_consent
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.service import register
from app.modules.journeys.service import attach_official_context, create_draft
from app.modules.registry.service import (
    list_submittable,
    register_service_version,
    select_service_for_journey,
    verify_service_version,
)
from app.security.errors import PolicyDenied

HASHER = PasswordHasher(rounds=1_000)
TODAY = date(2026, 11, 30)
ORIGIN = "https://edistrict.delhigovt.nic.in"


def _fields(**overrides: object) -> dict:
    values: dict = {
        "environment": "local",
        "service_id": "dl-income",
        "version": "2026-1",
        "display_name": "Income certificate",
        "jurisdiction": "Delhi",
        "source_ref": "delhi-revenue-circular-2024",
        "fee_inr": 15,
        "max_age_days": 30,
        "connector_id": "delhi-api",
        "connector_kind": "official_api",
        "destination_origin": ORIGIN,
    }
    values.update(overrides)
    return values


async def test_registry_copies_its_own_fee_and_hides_a_draft(db_session) -> None:
    draft = await register_service_version(db_session, **_fields())
    assert draft.verification_status == "draft"
    assert draft.official_api_supported is True
    assert draft.browser_permitted is False
    assert await list_submittable(db_session, TODAY) == []
    verified = await verify_service_version(
        db_session,
        service_id="dl-income",
        version="2026-1",
        verified_on=TODAY,
    )
    visible = await list_submittable(db_session, TODAY)
    assert len(visible) == 1
    assert visible[0].fee_inr == 15
    assert visible[0].submittable is True
    result = await register(
        db_session,
        login_id="owner@example.com",
        password="a-long-password",
        hasher=HASHER,
    )
    journey = await create_draft(db_session, result.user)
    await select_service_for_journey(
        db_session,
        user=result.user,
        journey_id=journey.id,
        service_id="dl-income",
        version="2026-1",
        today=TODAY,
    )
    assert journey.fee_inr == verified.fee_inr
    assert journey.connector_id == "delhi-api"
    assert journey.service_version == "dl-income@2026-1"
    assert journey.destination_origin == ORIGIN


async def test_stale_mock_and_duplicate_versions_are_rejected(db_session) -> None:
    await register_service_version(db_session, **_fields(max_age_days=1))
    await verify_service_version(
        db_session,
        service_id="dl-income",
        version="2026-1",
        verified_on=TODAY - timedelta(days=2),
    )
    assert await list_submittable(db_session, TODAY) == []
    result = await register(
        db_session,
        login_id="owner@example.com",
        password="a-long-password",
        hasher=HASHER,
    )
    journey = await create_draft(db_session, result.user)
    with pytest.raises(PolicyDenied) as stale:
        await select_service_for_journey(
            db_session,
            user=result.user,
            journey_id=journey.id,
            service_id="dl-income",
            version="2026-1",
            today=TODAY,
        )
    assert stale.value.code == "service_stale"
    assert journey.fee_inr is None

    with pytest.raises(PolicyDenied) as mocked:
        await register_service_version(
            db_session,
            **_fields(
                service_id="dl-mock",
                version="m1",
                connector_kind=" MOCK ",
                environment="production",
            ),
        )
    assert mocked.value.code == "mock_forbidden"
    await register_service_version(
        db_session,
        **_fields(service_id="dl-mock", version="m1", connector_kind="mock"),
    )
    with pytest.raises(PolicyDenied) as unverifiable:
        await verify_service_version(
            db_session,
            service_id="dl-mock",
            version="m1",
            verified_on=TODAY,
        )
    assert unverifiable.value.code == "mock_not_verifiable"

    await db_session.commit()
    with pytest.raises(ServiceVersionAlreadyRegistered):
        await register_service_version(db_session, **_fields())


async def test_verified_definition_and_active_consent_cannot_change(db_session) -> None:
    row = await register_service_version(db_session, **_fields())
    row.fee_inr = 99
    with pytest.raises(PolicyDenied) as frozen:
        await db_session.flush()
    assert frozen.value.code == "service_immutable"
    await db_session.rollback()

    await register_service_version(db_session, **_fields())
    await register_service_version(db_session, **_fields(version="2026-2", fee_inr=40))
    await verify_service_version(
        db_session, service_id="dl-income", version="2026-1", verified_on=TODAY
    )
    await verify_service_version(
        db_session, service_id="dl-income", version="2026-2", verified_on=TODAY
    )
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
    await select_service_for_journey(
        db_session,
        user=user,
        journey_id=journey.id,
        service_id="dl-income",
        version="2026-1",
        today=TODAY,
    )
    await attach_official_context(
        db_session,
        user=user,
        journey_id=journey.id,
        service_version=journey.service_version,
        destination_origin=ORIGIN,
        connector_id="delhi-api",
        fee_inr=15,
        application_payload_hash="abc123",
        document_ids=("doc-1",),
        consent_text_version="consent-v1",
        pinned_origins=(ORIGIN,),
    )
    await record_consent(db_session, user=user, journey_id=journey.id)
    with pytest.raises(PolicyDenied) as blocked:
        await select_service_for_journey(
            db_session,
            user=user,
            journey_id=journey.id,
            service_id="dl-income",
            version="2026-2",
            today=TODAY,
        )
    assert blocked.value.code == "consent_not_usable"
    assert journey.fee_inr == 15
    with pytest.raises(ResourceNotFound):
        await select_service_for_journey(
            db_session,
            user=user,
            journey_id=journey.id,
            service_id="missing",
            version="2026-1",
            today=TODAY,
        )
