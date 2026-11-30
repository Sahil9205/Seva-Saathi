"""Journey transitions.

The citizen can save answers and request submission. A connector is the only
caller that may record evidence. HTTP does not accept a receipt or a new state.
"""

import re
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consent import ConsentRecord
from app.models.journey import Journey
from app.models.user import User
from app.modules.audit.writer import append_audit
from app.modules.consent.service import consume_consent
from app.modules.documents.service import assert_documents_matched, require_known_documents
from app.modules.identity.actors import actor_from_user
from app.modules.journeys.service import get_journey
from app.modules.registry.service import load_service_version, require_submittable
from app.security.access import Operation, assert_operation_allowed, assert_worker_scope
from app.security.consent import (
    assert_consent_usable,
    assert_same_payload,
    canonical_hash,
    consent_binding_hash,
    idempotency_key,
)
from app.security.errors import PolicyDenied
from app.security.fields import assert_client_payload, assert_field_attribution
from app.security.redaction import has_sensitive_text
from app.security.routing import IntegrationChoice, OperationCapability, select_integration
from app.security.submission import (
    ConnectorKind,
    SubmissionEvidence,
    Verification,
    assert_can_mark_submitted,
    assert_may_retry_submit,
)

_TEXT = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}$")
_NOT_READY = "The application is not ready for submission."
_TRANSITION = "That journey transition is not allowed."


async def bind_application(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    answers: dict[str, str | int | bool | None],
    document_ids: list[str],
    consent_text_version: str,
) -> Journey:
    """Store a hash of the citizen's answers. Fee and connector stay untouched."""
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.DRAFT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    if journey.state != "draft":
        raise PolicyDenied("application_locked", "The application can no longer be edited.")
    if await _active_consent(session, journey) is not None:
        raise PolicyDenied("consent_not_usable", "A consent is already active for this journey.")
    _require_selected_service(journey)
    payload = _answers(answers)
    text_version = _token(consent_text_version)
    documents = _documents(document_ids)
    await require_known_documents(session, journey, documents)
    journey.applicant_name = _applicant_name(payload)
    journey.application_payload_hash = canonical_hash(payload)
    journey.document_ids = list(documents)
    journey.consent_text_version = text_version
    journey.updated_at = datetime.now(UTC)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="application_bound",
        details={"outcome": "bound", "payload_hash": journey.application_payload_hash},
    )
    return journey


async def request_submit(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    today: date,
) -> Journey:
    """Ask the workflow to submit. This does not mark the journey submitted."""
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.SUBMIT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    payload_hash = journey.application_payload_hash or ""
    if journey.idempotency_key is not None:
        assert_same_payload(
            stored_payload_hash=journey.submitted_payload_hash or "",
            new_payload_hash=payload_hash,
        )
        return journey
    if journey.state != "draft":
        assert_may_retry_submit(journey.state)
        raise PolicyDenied("application_incomplete", _NOT_READY)
    _require_selected_service(journey)
    if not payload_hash or not journey.consent_text_version:
        raise PolicyDenied("application_incomplete", _NOT_READY)
    service_id, version = _split_version(journey.service_version)
    row = await load_service_version(session, service_id, version)
    require_submittable(row, today)
    await assert_documents_matched(session, journey)
    await _assert_active_consent(session, user, journey)
    key = idempotency_key(user_id=str(user.id), operation="submit", payload_hash=payload_hash)
    journey.idempotency_key = key
    journey.submitted_payload_hash = payload_hash
    journey.state = "submit_requested"
    journey.updated_at = datetime.now(UTC)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise PolicyDenied(
            "idempotency_conflict",
            "This operation was already used with a different application.",
        ) from exc
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="submit_requested",
        details={"outcome": "requested", "payload_hash": payload_hash, "service_id": service_id},
    )
    return journey


async def begin_execution(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    today: date,
    api_authorized: bool,
    api_healthy: bool,
) -> Journey:
    """Worker entry. Health flags are server facts. No HTTP route passes them in."""
    if type(api_authorized) is not bool or type(api_healthy) is not bool:
        raise PolicyDenied("integration_stopped", "The official service cannot be reached.")
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.SUBMIT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    assert_worker_scope(
        job_user_id=str(user.id),
        resource_user_id=str(journey.user_id),
        actor_user_id=str(user.id),
    )
    payload_hash = journey.application_payload_hash or ""
    if journey.state == "execution_in_progress":
        assert_same_payload(
            stored_payload_hash=journey.submitted_payload_hash or "",
            new_payload_hash=payload_hash,
        )
        return journey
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
        raise PolicyDenied("integration_stopped", "The official service cannot be reached.")
    if choice is IntegrationChoice.GUIDED_HANDOFF:
        raise PolicyDenied(
            "handoff_not_automated",
            "A guided handoff is not an automated submission.",
        )
    await consume_consent(session, user=user, journey_id=journey.id)
    journey.state = "execution_in_progress"
    journey.updated_at = datetime.now(UTC)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="execution_started",
        details={
            "outcome": "started",
            "service_id": service_id,
            "connector_id": row.connector_id,
        },
    )
    return journey


async def apply_connector_result(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    evidence: SubmissionEvidence,
) -> Journey:
    """Record what the connector actually observed. The client cannot call this."""
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.SUBMIT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    assert_worker_scope(
        job_user_id=str(user.id),
        resource_user_id=str(journey.user_id),
        actor_user_id=str(user.id),
    )
    service_id, version = _split_version(journey.service_version)
    row = await load_service_version(session, service_id, version)
    if evidence.connector_kind.value != row.connector_kind:
        raise PolicyDenied(
            "submission_not_official",
            "This result is not an official government submission.",
        )
    if evidence.verification is Verification.UNKNOWN:
        if journey.state == "submission_unknown":
            return journey
        if journey.state != "execution_in_progress":
            raise PolicyDenied("journey_state_invalid", _TRANSITION)
        journey.state = "submission_unknown"
        journey.updated_at = datetime.now(UTC)
        await session.flush()
        await append_audit(
            session,
            user_id=user.id,
            journey_id=journey.id,
            operation="submission_unknown",
            details={"outcome": "unknown", "connector_id": row.connector_id},
        )
        return journey
    if journey.state == "submitted" and journey.submission_reference == evidence.reference:
        return journey
    if journey.state not in {"execution_in_progress", "submission_unknown"}:
        assert_may_retry_submit(journey.state)
        raise PolicyDenied("journey_state_invalid", _TRANSITION)
    assert_can_mark_submitted(evidence)
    journey.submission_reference = _reference(evidence.reference)
    journey.state = "submitted"
    journey.updated_at = datetime.now(UTC)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="submission_recorded",
        details={"outcome": "submitted", "connector_id": row.connector_id},
    )
    return journey


async def record_official_decision(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    decision: str,
) -> Journey:
    """Approved or rejected comes from a later official status check. No HTTP route."""
    if decision not in {"approved", "rejected"}:
        raise PolicyDenied("journey_state_invalid", _TRANSITION)
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.SUBMIT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    if journey.state != "submitted":
        raise PolicyDenied("journey_state_invalid", _TRANSITION)
    journey.state = decision
    journey.updated_at = datetime.now(UTC)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="official_decision",
        details={"outcome": decision},
    )
    return journey


async def accept_browser(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
) -> Journey:
    """The citizen authorises a browser session only when the registry allows one."""
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.DRAFT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    if journey.state not in {"draft", "submit_requested"}:
        raise PolicyDenied("journey_state_invalid", _TRANSITION)
    service_id, version = _split_version(journey.service_version)
    row = await load_service_version(session, service_id, version)
    if row.official_api_supported or not row.browser_permitted:
        raise PolicyDenied(
            "browser_not_permitted",
            "This service does not accept a browser session.",
        )
    journey.browser_accepted = True
    journey.updated_at = datetime.now(UTC)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="browser_accepted",
        details={"outcome": "accepted", "service_id": service_id},
    )
    return journey


def _require_selected_service(journey: Journey) -> None:
    if (
        not journey.service_version
        or not journey.destination_origin
        or not journey.connector_id
        or journey.fee_inr is None
    ):
        raise PolicyDenied("application_incomplete", _NOT_READY)


def _split_version(value: str | None) -> tuple[str, str]:
    if not value or value.count("@") != 1:
        raise PolicyDenied("application_incomplete", _NOT_READY)
    service_id, version = value.split("@", 1)
    if not service_id or not version:
        raise PolicyDenied("application_incomplete", _NOT_READY)
    return service_id, version


async def _assert_active_consent(session: AsyncSession, user: User, journey: Journey) -> None:
    record = await _active_consent(session, journey)
    if record is None:
        raise PolicyDenied("application_incomplete", _NOT_READY)
    current = consent_binding_hash(
        user_id=str(user.id),
        journey_id=str(journey.id),
        application_id=str(journey.id),
        service_version=journey.service_version or "",
        operation="submit",
        destination_origin=journey.destination_origin or "",
        connector_id=journey.connector_id or "",
        fee_inr=journey.fee_inr,
        application_payload_hash=journey.application_payload_hash or "",
        document_ids=tuple(journey.document_ids or ()),
        consent_text_version=journey.consent_text_version or "",
    )
    assert_consent_usable(
        consent_status=record.consent_status,
        binding_hash=record.binding_hash,
        current_hash=current,
        consumed=record.consumed,
    )


async def _active_consent(session: AsyncSession, journey: Journey) -> ConsentRecord | None:
    return await session.scalar(
        select(ConsentRecord).where(
            ConsentRecord.journey_id == journey.id,
            ConsentRecord.user_id == journey.user_id,
            ConsentRecord.consumed.is_(False),
            ConsentRecord.consent_status == "active",
        )
    )


def _applicant_name(payload: dict[str, str | int | bool | None]) -> str:
    value = payload.get("applicant_name")
    if not isinstance(value, str) or value != value.strip() or not 1 <= len(value) <= 120:
        raise PolicyDenied("application_incomplete", _NOT_READY)
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise PolicyDenied("application_incomplete", _NOT_READY)
    return value


def _answers(answers: dict[str, str | int | bool | None]) -> dict[str, str | int | bool | None]:
    if not isinstance(answers, dict) or not answers or len(answers) > 40:
        raise PolicyDenied("client_payload_rejected", "The fields list is invalid.")
    assert_client_payload(answers)
    cleaned: dict[str, str | int | bool | None] = {}
    for key, value in answers.items():
        if not isinstance(key, str) or key != key.strip() or not 1 <= len(key) <= 80:
            raise PolicyDenied("client_payload_rejected", "The fields list is invalid.")
        if type(value) not in (str, int, bool) and value is not None:
            raise PolicyDenied("client_payload_rejected", "The fields list is invalid.")
        if isinstance(value, str) and len(value) > 500:
            raise PolicyDenied("client_payload_rejected", "The fields list is invalid.")
        cleaned[key] = value
    if "total_family_income" in cleaned:
        attribution = cleaned.get("income_attribution")
        assert_field_attribution(
            field_id="total_family_income",
            attribution=attribution if isinstance(attribution, str) else "",
        )
    return cleaned


def _documents(document_ids: list[str]) -> tuple[str, ...]:
    if not isinstance(document_ids, list) or len(document_ids) > 20:
        raise PolicyDenied("documents_invalid", "Document ids on the consent are invalid.")
    documents = tuple(document_ids)
    if any(not isinstance(item, str) or not item for item in documents):
        raise PolicyDenied("documents_invalid", "Document ids on the consent are invalid.")
    if len(set(documents)) != len(documents):
        raise PolicyDenied("documents_invalid", "Document ids on the consent are invalid.")
    return documents


def _token(value: object) -> str:
    if not isinstance(value, str) or _TEXT.fullmatch(value) is None:
        raise PolicyDenied("client_payload_rejected", "The fields list is invalid.")
    return value


def _reference(value: str | None) -> str:
    if not isinstance(value, str) or value != value.strip() or not 1 <= len(value) <= 120:
        raise PolicyDenied(
            "submission_unverified",
            "Submission needs an official receipt or reference.",
        )
    if has_sensitive_text(value):
        raise PolicyDenied(
            "submission_unverified",
            "Submission needs an official receipt or reference.",
        )
    return value


def official_evidence(kind: str, reference: str) -> SubmissionEvidence:
    """Build evidence for a server-side test or a future connector. Not an HTTP body."""
    try:
        connector_kind = ConnectorKind(kind)
    except ValueError as exc:
        raise PolicyDenied(
            "submission_not_official",
            "This result is not an official government submission.",
        ) from exc
    return SubmissionEvidence(connector_kind, Verification.OFFICIAL_RECEIPT, reference)
