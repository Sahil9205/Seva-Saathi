from datetime import UTC, date, datetime

import pytest

from app.models.user import User
from app.modules.connectors.dispatch import run_connector
from app.modules.connectors.live import assert_live_call_allowed
from app.modules.connectors.port import ConnectorFailed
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
from app.security.submission import SubmissionEvidence

HASHER = PasswordHasher(rounds=1_000)
TODAY = date(2026, 11, 30)
ORIGIN = "https://edistrict.delhigovt.nic.in"


class _LiveRunner:
    """A marked runner. execute is not a government client and must not be reached."""

    def __init__(self) -> None:
        self.connector_id = "delhi-api"
        self.kind = "official_api"
        self.live = True
        self.calls = 0

    def execute(self, *, payload_hash: str) -> SubmissionEvidence:
        del payload_hash
        self.calls += 1
        raise ConnectorFailed()


async def _requested(db_session):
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
    await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    return user, journey


def test_the_live_gate_opens_only_when_every_review_is_true() -> None:
    assert_live_call_allowed(
        official_docs_checked=True,
        access_checked=True,
        terms_checked=True,
        counsel_reviewed=True,
    )
    with pytest.raises(PolicyDenied) as denied:
        assert_live_call_allowed(
            official_docs_checked=True,
            access_checked=True,
            terms_checked=True,
            counsel_reviewed=False,
        )
    assert denied.value.code == "live_service_closed"


async def test_a_live_runner_is_refused_before_execution(db_session) -> None:
    user, journey = await _requested(db_session)
    runner = _LiveRunner()
    with pytest.raises(PolicyDenied) as denied:
        await run_connector(
            db_session,
            user=user,
            journey_id=journey.id,
            today=TODAY,
            environment="local",
            api_authorized=True,
            api_healthy=True,
            runners={"delhi-api": runner},
        )
    assert denied.value.code == "live_service_closed"
    assert runner.calls == 0
    assert journey.state == "submit_requested"
    assert journey.submission_reference is None
