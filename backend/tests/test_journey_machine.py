from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.models.consent import ConsentRecord
from app.models.user import User
from app.modules.consent.service import record_consent
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.service import register
from app.modules.journeys.machine import (
    accept_browser,
    apply_connector_result,
    begin_execution,
    bind_application,
    official_evidence,
    record_official_decision,
    request_submit,
)
from app.modules.journeys.service import create_draft
from app.modules.registry.service import (
    register_service_version,
    select_service_for_journey,
    verify_service_version,
)
from app.security.errors import PolicyDenied
from app.security.submission import ConnectorKind, SubmissionEvidence, Verification

HASHER = PasswordHasher(rounds=1_000)
TODAY = date(2026, 11, 30)
ORIGIN = "https://edistrict.delhigovt.nic.in"


def _service(**overrides: object) -> dict:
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


async def _prepared(db_session, login: str = "owner@example.com", **service):
    fields = _service(**service)
    await register_service_version(db_session, **fields)
    await verify_service_version(
        db_session,
        service_id=str(fields["service_id"]),
        version=str(fields["version"]),
        verified_on=TODAY,
    )
    result = await register(
        db_session,
        login_id=login,
        password="a-long-password",
        hasher=HASHER,
    )
    user = await db_session.get(User, result.user.id)
    assert user is not None
    journey = await create_draft(db_session, user)
    await select_service_for_journey(
        db_session,
        user=user,
        journey_id=journey.id,
        service_id=str(fields["service_id"]),
        version=str(fields["version"]),
        today=TODAY,
    )
    await bind_application(
        db_session,
        user=user,
        journey_id=journey.id,
        answers={"applicant_name": "Asha"},
        document_ids=["doc-1"],
        consent_text_version="consent-v1",
    )
    assert journey.fee_inr == 15
    return user, journey


async def _verified(db_session, user: User) -> User:
    user.identity_verified = True
    user.updated_at = datetime.now(UTC)
    await db_session.flush()
    return user


async def test_request_does_not_submit_and_replay_keeps_the_same_result(db_session) -> None:
    user, journey = await _prepared(db_session)
    with pytest.raises(PolicyDenied) as unverified:
        await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    assert unverified.value.code == "verified_sign_in_required"
    await _verified(db_session, user)
    with pytest.raises(PolicyDenied) as missing_consent:
        await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    assert missing_consent.value.code == "application_incomplete"
    await record_consent(db_session, user=user, journey_id=journey.id)
    requested = await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    assert requested.state == "submit_requested"
    assert requested.submission_reference is None
    assert requested.fee_inr == 15
    again = await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    assert again.state == "submit_requested"
    with pytest.raises(PolicyDenied) as unhealthy:
        await begin_execution(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            api_authorized=False,
            api_healthy=False,
        )
    assert unhealthy.value.code == "integration_stopped"
    assert journey.state == "submit_requested"
    consent = await db_session.scalar(
        select(ConsentRecord).where(ConsentRecord.journey_id == journey.id)
    )
    assert consent is not None
    assert consent.consumed is False


async def test_official_receipt_submits_and_unknown_is_not_retried(db_session) -> None:
    user, journey = await _prepared(db_session)
    await _verified(db_session, user)
    await record_consent(db_session, user=user, journey_id=journey.id)
    await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    started = await begin_execution(
        db_session,
        user=user,
        journey_id=journey.id,
        today=TODAY,
        api_authorized=True,
        api_healthy=True,
    )
    assert started.state == "execution_in_progress"
    with pytest.raises(PolicyDenied) as mocked:
        await apply_connector_result(
            db_session,
            user=user,
            journey_id=journey.id,
            evidence=SubmissionEvidence(ConnectorKind.MOCK, Verification.OFFICIAL_RECEIPT, "DL-1"),
        )
    assert mocked.value.code == "submission_not_official"
    assert journey.state == "execution_in_progress"
    unknown = await apply_connector_result(
        db_session,
        user=user,
        journey_id=journey.id,
        evidence=SubmissionEvidence(ConnectorKind.OFFICIAL_API, Verification.UNKNOWN, None),
    )
    assert unknown.state == "submission_unknown"
    replay = await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    assert replay.state == "submission_unknown"
    with pytest.raises(PolicyDenied) as retry:
        await begin_execution(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            api_authorized=True,
            api_healthy=True,
        )
    assert retry.value.code == "verify_before_retry"
    submitted = await apply_connector_result(
        db_session,
        user=user,
        journey_id=journey.id,
        evidence=official_evidence("official_api", "DL-100"),
    )
    assert submitted.state == "submitted"
    assert submitted.submission_reference == "DL-100"
    decided = await record_official_decision(
        db_session, user=user, journey_id=journey.id, decision="approved"
    )
    assert decided.state == "approved"
    with pytest.raises(PolicyDenied) as jumped:
        journey.state = "draft"
        await db_session.flush()
    assert jumped.value.code == "journey_state_invalid"


async def test_browser_needs_acceptance_and_handoff_does_not_start(db_session) -> None:
    user, journey = await _prepared(
        db_session,
        service_id="dl-browser",
        connector_id="delhi-browser",
        connector_kind="browser",
    )
    await _verified(db_session, user)
    with pytest.raises(PolicyDenied) as owned:
        await bind_application(
            db_session,
            user=user,
            journey_id=journey.id,
            answers={"fee_inr": 1},
            document_ids=["doc-1"],
            consent_text_version="consent-v1",
        )
    assert owned.value.code == "server_owned_field"
    with pytest.raises(PolicyDenied) as income:
        await bind_application(
            db_session,
            user=user,
            journey_id=journey.id,
            answers={"total_family_income": 300000},
            document_ids=["doc-1"],
            consent_text_version="consent-v1",
        )
    assert income.value.code == "clarification_required"
    await record_consent(db_session, user=user, journey_id=journey.id)
    await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    with pytest.raises(PolicyDenied) as stopped:
        await begin_execution(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            api_authorized=True,
            api_healthy=True,
        )
    assert stopped.value.code == "integration_stopped"
    await accept_browser(db_session, user=user, journey_id=journey.id)
    started = await begin_execution(
        db_session,
        user=user,
        journey_id=journey.id,
        today=TODAY,
        api_authorized=False,
        api_healthy=False,
    )
    assert started.state == "execution_in_progress"

    other, other_journey = await _prepared(
        db_session,
        login="handoff@example.com",
        service_id="dl-handoff",
        version="2026-2",
        connector_id="delhi-handoff",
        connector_kind="handoff",
    )
    await _verified(db_session, other)
    await record_consent(db_session, user=other, journey_id=other_journey.id)
    await request_submit(db_session, user=other, journey_id=other_journey.id, today=TODAY)
    with pytest.raises(PolicyDenied) as handoff:
        await begin_execution(
            db_session,
            user=other,
            journey_id=other_journey.id,
            today=TODAY,
            api_authorized=True,
            api_healthy=True,
        )
    assert handoff.value.code == "handoff_not_automated"
    assert other_journey.state == "submit_requested"
    with pytest.raises(PolicyDenied) as browser:
        await accept_browser(db_session, user=other, journey_id=other_journey.id)
    assert browser.value.code == "browser_not_permitted"
