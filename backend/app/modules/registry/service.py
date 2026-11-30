"""Register a service version and copy its fee onto a journey.

Nothing in this module trusts a fee, connector, or verification flag from the client.
There is no HTTP route that inserts a row or marks one verified.
"""

import re
import uuid
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consent import ConsentRecord
from app.models.service_version import ServiceVersion
from app.models.user import User
from app.modules.audit.writer import append_audit
from app.modules.common.errors import ResourceNotFound, ServiceVersionAlreadyRegistered
from app.modules.identity.actors import actor_from_user
from app.modules.journeys.service import get_journey
from app.modules.registry.schemas import ServiceVersionResponse
from app.security.access import Operation, assert_operation_allowed
from app.security.errors import PolicyDenied
from app.security.origins import assert_pinned_https_origin
from app.security.routing import assert_mock_registration_allowed
from app.security.submission import assert_service_version_submittable

_SERVICE_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
_VERSION = re.compile(r"^[a-z0-9][a-z0-9._-]{0,31}$")
_SOURCE = re.compile(r"^[a-z0-9][a-z0-9._:-]{2,119}$")
_CONNECTOR = re.compile(r"^[a-z0-9][a-z0-9._:-]{1,79}$")
_KINDS = frozenset({"official_api", "browser", "handoff", "mock"})


def require_submittable(row: ServiceVersion, today: date) -> None:
    """Submit stays closed unless this version is verified and still in window."""
    if row.verified_on is None:
        age = 0
    else:
        age = (today - row.verified_on).days
    assert_service_version_submittable(
        verification_status=row.verification_status,
        age_days=age,
        max_age_days=row.max_age_days,
    )


def catalogue_entry(row: ServiceVersion, today: date) -> ServiceVersionResponse | None:
    """Hide drafts, stale rows, and the official fee until the version can be used."""
    try:
        require_submittable(row, today)
    except PolicyDenied:
        return None
    return ServiceVersionResponse(
        service_id=row.service_id,
        version=row.version,
        display_name=row.display_name,
        jurisdiction=row.jurisdiction,
        verification_status=row.verification_status,
        submittable=True,
        fee_inr=row.fee_inr,
    )


async def register_service_version(
    session: AsyncSession,
    *,
    environment: str,
    service_id: str,
    version: str,
    display_name: str,
    jurisdiction: str,
    source_ref: str,
    fee_inr: int,
    max_age_days: int,
    connector_id: str,
    connector_kind: str,
    destination_origin: str,
) -> ServiceVersion:
    service_id = _token(service_id, _SERVICE_ID)
    version = _token(version, _VERSION)
    if len(f"{service_id}@{version}") > 120:
        raise PolicyDenied("service_rejected", "That service definition is not valid.")
    if not isinstance(connector_kind, str):
        raise PolicyDenied("service_rejected", "That service definition is not valid.")
    kind = connector_kind.strip().lower()
    if kind not in _KINDS:
        raise PolicyDenied("service_rejected", "That service definition is not valid.")
    assert_mock_registration_allowed(environment=environment, connector_kind=kind)
    origin = assert_pinned_https_origin(destination_origin, (destination_origin,))
    official, browser, handoff = _capability(kind)
    row = ServiceVersion(
        service_id=service_id,
        version=version,
        display_name=_label(display_name, 160),
        jurisdiction=_label(jurisdiction, 80),
        source_ref=_token(source_ref, _SOURCE),
        fee_inr=_whole(fee_inr, minimum=0),
        verification_status="draft",
        verified_on=None,
        max_age_days=_whole(max_age_days, minimum=1),
        connector_id=_token(connector_id, _CONNECTOR),
        connector_kind=kind,
        destination_origin=origin,
        official_api_supported=official,
        browser_permitted=browser,
        handoff_pinned=handoff,
        created_at=datetime.now(UTC),
    )
    session.add(row)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ServiceVersionAlreadyRegistered() from exc
    return row


async def verify_service_version(
    session: AsyncSession,
    *,
    service_id: str,
    version: str,
    verified_on: date,
) -> ServiceVersion:
    """Server-side review. No HTTP route calls this."""
    row = await _exact(session, service_id, version)
    if row.connector_kind == "mock":
        raise PolicyDenied(
            "mock_not_verifiable",
            "A mock service cannot be verified for submission.",
        )
    if row.verification_status != "draft":
        raise PolicyDenied("service_immutable", "A verified service version cannot be edited.")
    row.verification_status = "verified"
    row.verified_on = verified_on
    await session.flush()
    return row


async def list_submittable(session: AsyncSession, today: date) -> list[ServiceVersionResponse]:
    rows = (
        await session.scalars(
            select(ServiceVersion).order_by(ServiceVersion.service_id, ServiceVersion.version)
        )
    ).all()
    visible = [entry for row in rows if (entry := catalogue_entry(row, today)) is not None]
    return visible


async def select_service_for_journey(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    service_id: str,
    version: str,
    today: date,
) -> ServiceVersion:
    """Copy fee, origin, and connector from the registry row. Ignore any client fee."""
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.DRAFT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    row = await _exact(session, service_id, version)
    require_submittable(row, today)
    active = await session.scalar(
        select(ConsentRecord).where(
            ConsentRecord.journey_id == journey.id,
            ConsentRecord.user_id == user.id,
            ConsentRecord.consumed.is_(False),
            ConsentRecord.consent_status == "active",
        )
    )
    if active is not None:
        raise PolicyDenied("consent_not_usable", "A consent is already active for this journey.")
    journey.service_version = f"{row.service_id}@{row.version}"
    journey.destination_origin = row.destination_origin
    journey.connector_id = row.connector_id
    journey.fee_inr = row.fee_inr
    journey.updated_at = datetime.now(UTC)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="service_selected",
        details={
            "outcome": "selected",
            "service_id": row.service_id,
            "connector_id": row.connector_id,
            "origin": row.destination_origin,
        },
    )
    return row


async def load_service_version(
    session: AsyncSession, service_id: str, version: str
) -> ServiceVersion:
    """Return one registry row. Missing rows use the same not-found error as other reads."""
    return await _exact(session, service_id, version)


async def _exact(session: AsyncSession, service_id: str, version: str) -> ServiceVersion:
    row = await session.scalar(
        select(ServiceVersion).where(
            ServiceVersion.service_id == service_id,
            ServiceVersion.version == version,
        )
    )
    if row is None:
        raise ResourceNotFound()
    return row


def _capability(kind: str) -> tuple[bool, bool, bool]:
    if kind == "official_api":
        return True, False, False
    if kind == "browser":
        return False, True, False
    if kind == "handoff":
        return False, False, True
    return False, False, False


def _token(value: object, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise PolicyDenied("service_rejected", "That service definition is not valid.")
    return value


def _label(value: object, limit: int) -> str:
    if not isinstance(value, str) or value != value.strip() or not 1 <= len(value) <= limit:
        raise PolicyDenied("service_rejected", "That service definition is not valid.")
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise PolicyDenied("service_rejected", "That service definition is not valid.")
    return value


def _whole(value: object, *, minimum: int) -> int:
    if type(value) is not int or value < minimum:
        raise PolicyDenied("service_rejected", "That service definition is not valid.")
    return value
