import os
import sqlite3
import subprocess
import sys
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from app.models.job import Job
from app.models.user import User
from app.modules.connectors.port import ConnectorFailed
from app.modules.consent.service import record_consent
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
from app.security.access import assert_job_signature
from app.security.errors import PolicyDenied
from app.security.posture import LOCAL_DEV_JOB_SECRET
from app.security.submission import SubmissionEvidence

HASHER = PasswordHasher(rounds=1_000)
TODAY = date(2026, 11, 30)
ORIGIN = "https://edistrict.delhigovt.nic.in"
SECRET = LOCAL_DEV_JOB_SECRET


class _CountingRunner:
    def __init__(self) -> None:
        self.connector_id = "delhi-api"
        self.kind = "official_api"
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
    journey = await request_submit(
        db_session, user=user, journey_id=journey.id, today=TODAY
    )
    return user, journey


async def test_submit_queues_one_signed_job_and_a_replay_does_not_queue_another(db_session) -> None:
    user, journey = await _requested(db_session)
    first = await enqueue_submit_job(db_session, user=user, journey=journey, secret=SECRET)
    second = await enqueue_submit_job(db_session, user=user, journey=journey, secret=SECRET)
    assert first.id == second.id
    assert first.status == "queued"
    assert first.operation == "submit"
    assert first.outcome is None
    assert_job_signature(
        secret=SECRET,
        user_id=str(user.id),
        operation="submit",
        payload_hash=first.payload_hash,
        signature=first.signature,
    )
    count = await db_session.scalar(select(func.count()).select_from(Job))
    assert count == 1


async def test_worker_fails_closed_and_a_bad_signature_never_calls_the_runner(db_session) -> None:
    user, journey = await _requested(db_session)
    job = await enqueue_submit_job(db_session, user=user, journey=journey, secret=SECRET)
    runner = _CountingRunner()
    with pytest.raises(PolicyDenied) as stopped:
        await run_queued_jobs(
            db_session,
            secret=SECRET,
            environment="local",
            runners={"delhi-api": runner},
            probe=lambda: ("yes", True),  # type: ignore[arg-type]
        )
    assert stopped.value.code == "integration_stopped"
    assert runner.calls == 0
    assert job.status == "queued"
    finished = await run_queued_jobs(
        db_session,
        secret=SECRET,
        environment="local",
        runners={"delhi-api": runner},
    )
    assert runner.calls == 0
    assert finished[0].status == "finished"
    assert finished[0].outcome == "integration_stopped"
    assert journey.state == "submit_requested"
    assert journey.submission_reference is None
    again = await _requested_other(db_session)
    tampered = await enqueue_submit_job(
        db_session, user=again[0], journey=again[1], secret=SECRET
    )
    tampered.signature = "0" * 64
    await db_session.flush()
    runner.calls = 0
    done = await run_queued_jobs(
        db_session,
        secret=SECRET,
        environment="local",
        runners={"delhi-api": runner},
        probe=lambda: (True, True),
    )
    assert runner.calls == 0
    assert done[0].id == tampered.id
    assert done[0].outcome == "job_signature_invalid"
    assert again[1].state == "submit_requested"


async def _requested_other(db_session):
    result = await register(
        db_session,
        login_id="second@example.com",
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
    return user, journey


async def test_a_job_cannot_jump_from_queued_to_finished(db_session) -> None:
    user, journey = await _requested(db_session)
    job = await enqueue_submit_job(db_session, user=user, journey=journey, secret=SECRET)
    job.status = "finished"
    with pytest.raises(PolicyDenied) as denied:
        await db_session.flush()
    assert denied.value.code == "job_state_invalid"


async def test_http_submit_queues_a_job_and_there_is_no_worker_route(app) -> None:
    today = datetime.now(UTC).date()
    async with app.state.sessionmaker() as session:
        await register_service_version(
            session,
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
            session, service_id="dl-income", version="2026-1", verified_on=today
        )
        await session.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        registered = await http.post(
            "/api/v1/auth/register",
            json={"login_id": "owner@example.com", "password": "a-long-password"},
        )
        token = registered.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        created = await http.post("/api/v1/journeys", json={}, headers=headers)
        journey_id = created.json()["journey_id"]
        await http.post(
            f"/api/v1/journeys/{journey_id}/service",
            json={"service_id": "dl-income", "version": "2026-1"},
            headers=headers,
        )
        await http.post(
            f"/api/v1/journeys/{journey_id}/application",
            json={
                "answers": {"applicant_name": "Asha"},
                "document_ids": [],
                "consent_text_version": "consent-v1",
            },
            headers=headers,
        )
        me = await http.get("/api/v1/users/me", headers=headers)
        async with app.state.sessionmaker() as session:
            user = await session.get(User, uuid.UUID(me.json()["user_id"]))
            assert user is not None
            user.identity_verified = True
            user.updated_at = datetime.now(UTC)
            await session.commit()
        await http.post(f"/api/v1/journeys/{journey_id}/consent", json={}, headers=headers)
        requested = await http.post(
            f"/api/v1/journeys/{journey_id}/submit", json={}, headers=headers
        )
        assert requested.status_code == 200
        replay = await http.post(
            f"/api/v1/journeys/{journey_id}/submit", json={}, headers=headers
        )
        assert replay.status_code == 200
        missing = await http.post("/api/v1/jobs/run", json={})
        assert missing.status_code == 404
    async with app.state.sessionmaker() as session:
        jobs = list((await session.scalars(select(Job))).all())
    assert len(jobs) == 1
    assert jobs[0].status == "queued"
    assert jobs[0].signature != SECRET
    paths = {getattr(route, "path", "") for route in app.routes}
    assert not any(path.startswith("/api/v1/jobs") for path in paths)


def test_jobs_migration_stores_a_signature_and_not_the_secret(tmp_path: Path) -> None:
    database = tmp_path / "jobs.db"
    url = f"sqlite+aiosqlite:///{database.as_posix()}"
    backend = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DATABASE_URL"] = url
    completed = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    connection = sqlite3.connect(database)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(jobs)")}
    connection.close()
    assert {"signature", "payload_hash", "operation", "status", "outcome"} <= columns
    assert "secret" not in columns
    assert "receipt" not in columns
