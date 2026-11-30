"""Submit, queue, fail closed, then speak. This does not contact a government host."""

from datetime import UTC, date, datetime

from app.models.user import User
from app.modules.connectors.dispatch import run_connector
from app.modules.connectors.port import ConnectorFailed
from app.modules.consent.service import record_consent
from app.modules.conversation.service import explain_journey
from app.modules.identity.passwords import PasswordHasher
from app.modules.identity.service import register
from app.modules.jobs.service import enqueue_submit_job, run_queued_jobs
from app.modules.journeys.machine import bind_application, request_submit
from app.modules.journeys.service import create_draft
from app.modules.registry.service import (
    register_service_version,
    select_service_for_journey,
    verify_service_version,
)
from app.security.errors import PolicyDenied
from app.security.posture import LOCAL_DEV_JOB_SECRET
from app.security.submission import SubmissionEvidence

HASHER = PasswordHasher(rounds=1_000)
TODAY = date(2026, 11, 30)
ORIGIN = "https://edistrict.delhigovt.nic.in"


class _CountingRunner:
    def __init__(self, *, live: bool) -> None:
        self.connector_id = "delhi-api"
        self.kind = "official_api"
        self.live = live
        self.calls = 0

    def execute(self, *, payload_hash: str) -> SubmissionEvidence:
        del payload_hash
        self.calls += 1
        raise ConnectorFailed()


async def test_submit_queues_a_fail_closed_job_and_speech_does_not_say_submitted(
    db_session,
) -> None:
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
        connector_id="delhi-api",
        connector_kind="official_api",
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
    journey = await request_submit(
        db_session, user=user, journey_id=journey.id, today=TODAY
    )
    queued = await enqueue_submit_job(
        db_session, user=user, journey=journey, secret=LOCAL_DEV_JOB_SECRET
    )
    replay = await enqueue_submit_job(
        db_session, user=user, journey=journey, secret=LOCAL_DEV_JOB_SECRET
    )
    assert replay.id == queued.id
    runner = _CountingRunner(live=False)
    finished = await run_queued_jobs(
        db_session,
        secret=LOCAL_DEV_JOB_SECRET,
        environment="local",
        runners={"delhi-api": runner},
    )
    assert runner.calls == 0
    assert finished[0].outcome == "integration_stopped"
    assert journey.state == "submit_requested"
    assert journey.submission_reference is None
    card = await explain_journey(
        db_session,
        user=user,
        journey_id=journey.id,
        today=TODAY,
        language="en",
    )
    assert card.state == "submit_requested"
    assert "submitted" not in card.spoken.lower()
    assert "Asha" not in card.spoken
    assert "15 INR" in card.spoken
    live = _CountingRunner(live=True)
    try:
        await run_connector(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            environment="local",
            api_authorized=True,
            api_healthy=True,
            runners={"delhi-api": live},
        )
        raise AssertionError("a live runner was allowed to execute")
    except PolicyDenied as exc:
        assert exc.code == "live_service_closed"
    assert live.calls == 0
    assert journey.state == "submit_requested"
