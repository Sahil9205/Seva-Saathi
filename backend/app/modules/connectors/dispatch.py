"""Run the registry's connector. Health flags are server facts, not request fields.

There is no HTTP route. An official API that cannot run does not fall through
to a browser. A result is applied only when its kind matches the registry row.
"""

import uuid
from collections.abc import Mapping
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.journey import Journey
from app.models.user import User
from app.modules.connectors.live import assert_live_call_allowed
from app.modules.connectors.port import ConnectorFailed, ConnectorRunner
from app.modules.identity.actors import actor_from_user
from app.modules.journeys.machine import apply_connector_result, begin_execution
from app.modules.journeys.service import get_journey
from app.modules.registry.service import load_service_version, require_submittable
from app.security.access import Operation, assert_operation_allowed, assert_worker_scope
from app.security.errors import PolicyDenied
from app.security.routing import (
    IntegrationChoice,
    OperationCapability,
    assert_mock_registration_allowed,
    select_integration,
)
from app.security.submission import (
    ConnectorKind,
    SubmissionEvidence,
    Verification,
    assert_may_retry_submit,
)

_NOT_READY = "The application is not ready for submission."
_STOPPED = "The official service cannot be reached."
_NOT_OFFICIAL = "This result is not an official government submission."


async def run_connector(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    today: date,
    environment: str,
    api_authorized: bool,
    api_healthy: bool,
    runners: Mapping[str, ConnectorRunner],
    official_docs_checked: bool = False,
    access_checked: bool = False,
    terms_checked: bool = False,
    counsel_reviewed: bool = False,
) -> Journey:
    """Execute one runner after the citizen has already requested submission."""
    if type(api_authorized) is not bool or type(api_healthy) is not bool:
        raise PolicyDenied("integration_stopped", _STOPPED)
    for runner in runners.values():
        assert_mock_registration_allowed(environment=environment, connector_kind=runner.kind)
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.SUBMIT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    assert_worker_scope(
        job_user_id=str(user.id),
        resource_user_id=str(journey.user_id),
        actor_user_id=str(user.id),
    )
    if journey.state != "submit_requested":
        assert_may_retry_submit(journey.state)
        raise PolicyDenied("application_incomplete", _NOT_READY)
    service_id, version = _split_version(journey.service_version)
    row = await load_service_version(session, service_id, version)
    require_submittable(row, today)
    choice = select_integration(
        OperationCapability(
            official_api_supported=row.official_api_supported,
            api_authorized=api_authorized,
            api_healthy=api_healthy,
            browser_permitted_by_policy=row.browser_permitted,
            user_accepted_browser=journey.browser_accepted,
            handoff_pinned=row.handoff_pinned,
        )
    )
    if choice is IntegrationChoice.STOP:
        raise PolicyDenied("integration_stopped", _STOPPED)
    if choice is IntegrationChoice.GUIDED_HANDOFF:
        raise PolicyDenied(
            "handoff_not_automated",
            "A guided handoff is not an automated submission.",
        )
    runner = runners.get(row.connector_id)
    if runner is None or runner.kind != row.connector_kind:
        raise PolicyDenied("integration_stopped", _STOPPED)
    if getattr(runner, "live", False):
        assert_live_call_allowed(
            official_docs_checked=official_docs_checked,
            access_checked=access_checked,
            terms_checked=terms_checked,
            counsel_reviewed=counsel_reviewed,
        )
    started = await begin_execution(
        session,
        user=user,
        journey_id=journey.id,
        today=today,
        api_authorized=api_authorized,
        api_healthy=api_healthy,
    )
    payload_hash = started.submitted_payload_hash or started.application_payload_hash or ""
    evidence = _evidence_from_runner(runner, payload_hash=payload_hash, kind=row.connector_kind)
    if evidence.connector_kind.value != row.connector_kind:
        raise PolicyDenied("submission_not_official", _NOT_OFFICIAL)
    return await apply_connector_result(
        session,
        user=user,
        journey_id=journey.id,
        evidence=evidence,
    )


def _evidence_from_runner(
    runner: ConnectorRunner,
    *,
    payload_hash: str,
    kind: str,
) -> SubmissionEvidence:
    try:
        connector_kind = ConnectorKind(kind)
    except ValueError as exc:
        raise PolicyDenied("submission_not_official", _NOT_OFFICIAL) from exc
    try:
        return runner.execute(payload_hash=payload_hash)
    except ConnectorFailed:
        return SubmissionEvidence(connector_kind, Verification.UNKNOWN, None)


def _split_version(value: str | None) -> tuple[str, str]:
    if not value or value.count("@") != 1:
        raise PolicyDenied("application_incomplete", _NOT_READY)
    service_id, version = value.split("@", 1)
    if not service_id or not version:
        raise PolicyDenied("application_incomplete", _NOT_READY)
    return service_id, version
