"""Queue a submit job and run it with fail-closed health unless a probe is passed in.

The probe is a server callable. No HTTP body can say the official API is healthy.
"""

from collections.abc import Callable, Mapping
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import Job
from app.models.journey import Journey
from app.models.user import User
from app.modules.audit.writer import append_audit
from app.modules.connectors.dispatch import run_connector
from app.modules.connectors.port import ConnectorRunner
from app.security.access import assert_job_signature, assert_worker_scope, sign_job
from app.security.errors import PolicyDenied

_OPEN = ("queued", "running", "finished")


async def enqueue_submit_job(
    session: AsyncSession,
    *,
    user: User,
    journey: Journey,
    secret: str,
) -> Job:
    payload_hash = journey.submitted_payload_hash or ""
    if not payload_hash:
        raise PolicyDenied("application_incomplete", "The application is not ready for submission.")
    existing = await session.scalar(
        select(Job).where(
            Job.journey_id == journey.id,
            Job.user_id == user.id,
            Job.operation == "submit",
            Job.status.in_(_OPEN),
        )
    )
    if existing is not None:
        return existing
    now = datetime.now(UTC)
    job = Job(
        user_id=user.id,
        journey_id=journey.id,
        operation="submit",
        payload_hash=payload_hash,
        signature=sign_job(
            secret=secret,
            user_id=str(user.id),
            operation="submit",
            payload_hash=payload_hash,
        ),
        status="queued",
        created_at=now,
        updated_at=now,
    )
    session.add(job)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="job_queued",
        details={"outcome": "queued", "payload_hash": payload_hash},
    )
    return job


async def run_queued_jobs(
    session: AsyncSession,
    *,
    secret: str,
    environment: str,
    runners: Mapping[str, ConnectorRunner],
    probe: Callable[[], tuple[bool, bool]] | None = None,
) -> list[Job]:
    """Run every queued submit. The default probe says the official API is down."""
    authorized, healthy = (False, False) if probe is None else probe()
    if type(authorized) is not bool or type(healthy) is not bool:
        raise PolicyDenied("integration_stopped", "The official service cannot be reached.")
    queued = list(
        (
            await session.scalars(
                select(Job).where(Job.status == "queued").order_by(Job.created_at)
            )
        ).all()
    )
    finished: list[Job] = []
    for job in queued:
        owner = await session.get(User, job.user_id)
        if owner is None:
            await _mark_finished(session, job, "job_signature_invalid")
            finished.append(job)
            continue
        try:
            assert_job_signature(
                secret=secret,
                user_id=str(owner.id),
                operation=job.operation,
                payload_hash=job.payload_hash,
                signature=job.signature,
            )
            journey = await session.get(Journey, job.journey_id)
            if journey is None:
                raise PolicyDenied("application_incomplete", "The application is not ready.")
            assert_worker_scope(
                job_user_id=str(job.user_id),
                resource_user_id=str(journey.user_id),
                actor_user_id=str(owner.id),
            )
            job.status = "running"
            job.updated_at = datetime.now(UTC)
            await session.flush()
            result = await run_connector(
                session,
                user=owner,
                journey_id=journey.id,
                today=datetime.now(UTC).date(),
                environment=environment,
                api_authorized=authorized,
                api_healthy=healthy,
                runners=runners,
            )
            await _mark_finished(session, job, result.state)
        except PolicyDenied as exc:
            await _mark_finished(session, job, exc.code)
        finished.append(job)
    return finished


async def _mark_finished(session: AsyncSession, job: Job, outcome: str) -> None:
    """Move queued to running, then running to finished. A direct jump is rejected."""
    if job.status == "queued":
        job.status = "running"
        job.updated_at = datetime.now(UTC)
        await session.flush()
    job.outcome = outcome
    job.status = "finished"
    job.updated_at = datetime.now(UTC)
    await session.flush()
