from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from app.models.consent import ConsentRecord
from app.models.user import User
from app.modules.connectors.dispatch import run_connector
from app.modules.connectors.port import ConnectorFailed, UnreachableOfficialApi
from app.modules.consent.service import record_consent
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.service import register
from app.modules.journeys.machine import bind_application, request_submit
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


class _CountingRunner:
    def __init__(self, connector_id: str, kind: str, evidence: SubmissionEvidence) -> None:
        self.connector_id = connector_id
        self.kind = kind
        self.evidence = evidence
        self.calls = 0

    def execute(self, *, payload_hash: str) -> SubmissionEvidence:
        self.calls += 1
        if not payload_hash:
            raise ConnectorFailed()
        return self.evidence


class _FailingRunner:
    def __init__(self, connector_id: str, kind: str) -> None:
        self.connector_id = connector_id
        self.kind = kind
        self.calls = 0

    def execute(self, *, payload_hash: str) -> SubmissionEvidence:
        del payload_hash
        self.calls += 1
        raise ConnectorFailed()


async def _requested(db_session, *, kind: str = "official_api", connector_id: str = "delhi-api"):
    await register_service_version(
        db_session,
        environment="local",
        service_id="dl-income",
        version="2026-1",
        display_name="Income certificate",
        jurisdiction="Delhi",
        source_ref="delhi-revenue-circular-2024",
        fee_inr=15,
        max_age_days=30,
        connector_id=connector_id,
        connector_kind=kind,
        destination_origin=ORIGIN,
    )
    await verify_service_version(
        db_session,
        service_id="dl-income",
        version="2026-1",
        verified_on=TODAY,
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
    await bind_application(
        db_session,
        user=user,
        journey_id=journey.id,
        answers={"applicant_name": "Asha"},
        document_ids=[],
        consent_text_version="consent-v1",
    )
    await record_consent(db_session, user=user, journey_id=journey.id)
    await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    return user, journey


async def test_unhealthy_official_api_does_not_fall_through_to_a_browser(db_session) -> None:
    user, journey = await _requested(db_session)
    browser = _CountingRunner(
        "delhi-api",
        "browser",
        SubmissionEvidence(ConnectorKind.BROWSER, Verification.OFFICIAL_RECEIPT, "DL-1"),
    )
    with pytest.raises(PolicyDenied) as stopped:
        await run_connector(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            environment="local",
            api_authorized=False,
            api_healthy=False,
            runners={"delhi-api": browser},
        )
    assert stopped.value.code == "integration_stopped"
    assert browser.calls == 0
    assert journey.state == "submit_requested"
    consent = await db_session.scalar(
        select(ConsentRecord).where(ConsentRecord.journey_id == journey.id)
    )
    assert consent is not None
    assert consent.consumed is False


async def test_builtin_official_runner_does_not_invent_a_receipt(db_session) -> None:
    user, journey = await _requested(db_session)
    finished = await run_connector(
        db_session,
        user=user,
        journey_id=journey.id,
        today=TODAY,
        environment="local",
        api_authorized=True,
        api_healthy=True,
        runners={"delhi-api": UnreachableOfficialApi("delhi-api")},
    )
    assert finished.state == "submission_unknown"
    assert finished.submission_reference is None
    with pytest.raises(PolicyDenied) as retry:
        await run_connector(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            environment="local",
            api_authorized=True,
            api_healthy=True,
            runners={"delhi-api": UnreachableOfficialApi("delhi-api")},
        )
    assert retry.value.code == "verify_before_retry"


async def test_receipt_evidence_from_a_double_can_mark_submitted(db_session) -> None:
    """This runner is a test double. It does not contact a government host."""
    user, journey = await _requested(db_session)
    receipt = _CountingRunner(
        "delhi-api",
        "official_api",
        SubmissionEvidence(ConnectorKind.OFFICIAL_API, Verification.OFFICIAL_RECEIPT, "DL-100"),
    )
    finished = await run_connector(
        db_session,
        user=user,
        journey_id=journey.id,
        today=TODAY,
        environment="local",
        api_authorized=True,
        api_healthy=True,
        runners={"delhi-api": receipt},
    )
    assert receipt.calls == 1
    assert finished.state == "submitted"
    assert finished.submission_reference == "DL-100"


async def test_forged_kind_and_mock_runners_cannot_mark_submitted(db_session) -> None:
    user, journey = await _requested(db_session)
    forged = _CountingRunner(
        "delhi-api",
        "official_api",
        SubmissionEvidence(ConnectorKind.MOCK, Verification.OFFICIAL_RECEIPT, "DL-FAKE"),
    )
    with pytest.raises(PolicyDenied) as denied:
        await run_connector(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            environment="local",
            api_authorized=True,
            api_healthy=True,
            runners={"delhi-api": forged},
        )
    assert denied.value.code == "submission_not_official"
    assert forged.calls == 1
    assert journey.state == "execution_in_progress"
    assert journey.submission_reference is None

    mock = _CountingRunner(
        "delhi-api",
        "mock",
        SubmissionEvidence(ConnectorKind.MOCK, Verification.OFFICIAL_RECEIPT, "DL-FAKE"),
    )
    with pytest.raises(PolicyDenied) as production:
        await run_connector(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            environment="production",
            api_authorized=True,
            api_healthy=True,
            runners={"delhi-api": mock},
        )
    assert production.value.code == "mock_forbidden"
    assert mock.calls == 0


async def test_a_failed_runner_stays_unknown(db_session) -> None:
    user, journey = await _requested(db_session)
    runner = _FailingRunner("delhi-api", "official_api")
    finished = await run_connector(
        db_session,
        user=user,
        journey_id=journey.id,
        today=TODAY,
        environment="local",
        api_authorized=True,
        api_healthy=True,
        runners={"delhi-api": runner},
    )
    assert runner.calls == 1
    assert finished.state == "submission_unknown"
    assert finished.submission_reference is None
