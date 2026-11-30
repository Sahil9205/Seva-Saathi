"""Accept a file, keep its hash, and match the subject on the server.

Malware scanning and EXIF removal are not done here. The bytes are not written
to the database, the response, or the audit row.
"""

import base64
import hashlib
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consent import ConsentRecord
from app.models.document import Document
from app.models.journey import Journey
from app.models.user import User
from app.modules.audit.writer import append_audit
from app.modules.identity.actors import actor_from_user
from app.modules.journeys.service import get_journey
from app.security.access import Operation, assert_operation_allowed
from app.security.data_protection import assert_document_subject
from app.security.errors import PolicyDenied

MAX_DOCUMENT_BYTES = 2_000_000
_MAX_ENCODED = 4 * ((MAX_DOCUMENT_BYTES + 2) // 3)
_SIGNATURES = {
    "application/pdf": b"%PDF",
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
}
_NOT_READY = "The application is not ready for submission."


def inspect_upload(media_type: str, content: bytes) -> tuple[str, int, str]:
    """Return the media type, size, and sha256. Reject a type that does not match the bytes."""
    if media_type not in _SIGNATURES:
        raise PolicyDenied("document_rejected", "That file type is not accepted.")
    if not isinstance(content, bytes) or not content or len(content) > MAX_DOCUMENT_BYTES:
        raise PolicyDenied("document_rejected", "That file cannot be accepted.")
    if not content.startswith(_SIGNATURES[media_type]):
        raise PolicyDenied("document_rejected", "That file cannot be accepted.")
    digest = hashlib.sha256(content).hexdigest()
    return media_type, len(content), digest


async def upload_document(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    media_type: str,
    content_base64: str,
) -> Document:
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.UPLOAD_DOCUMENT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    if journey.state != "draft":
        raise PolicyDenied("application_locked", "The application can no longer be edited.")
    if await _active_consent(session, journey) is not None:
        raise PolicyDenied("consent_not_usable", "A consent is already active for this journey.")
    declared, size, digest = inspect_upload(media_type, _decode(content_base64))
    document = Document(
        user_id=user.id,
        journey_id=journey.id,
        content_sha256=digest,
        byte_size=size,
        media_type=declared,
        subject_matched=False,
        created_at=datetime.now(UTC),
    )
    session.add(document)
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="document_uploaded",
        details={"outcome": "uploaded", "document_id": str(document.id), "payload_hash": digest},
    )
    return document


async def list_documents(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
) -> list[Document]:
    journey = await get_journey(session, user=user, journey_id=journey_id)
    rows = await session.scalars(
        select(Document)
        .where(Document.journey_id == journey.id, Document.user_id == user.id)
        .order_by(Document.created_at)
    )
    return list(rows.all())


async def record_extracted_subject(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    document_id: uuid.UUID,
    subject_name: str,
) -> Document:
    """Compare a worker-extracted name with the applicant. No HTTP route calls this."""
    actor = actor_from_user(user)
    assert_operation_allowed(actor, Operation.UPLOAD_DOCUMENT)
    journey = await get_journey(session, user=user, journey_id=journey_id)
    document = await _owned(session, journey, document_id)
    if document.subject_matched:
        raise PolicyDenied("document_immutable", "A matched document cannot be edited.")
    if not journey.applicant_name:
        raise PolicyDenied("application_incomplete", _NOT_READY)
    assert_document_subject(applicant_name=journey.applicant_name, subject_name=subject_name)
    document.subject_matched = True
    await session.flush()
    await append_audit(
        session,
        user_id=user.id,
        journey_id=journey.id,
        operation="document_subject_matched",
        details={"outcome": "matched", "document_id": str(document.id)},
    )
    return document


async def require_known_documents(
    session: AsyncSession,
    journey: Journey,
    document_ids: tuple[str, ...],
) -> None:
    """Every listed id must already be an upload on this journey."""
    for document_id in document_ids:
        await _owned(session, journey, _parse_id(document_id))


async def assert_documents_matched(session: AsyncSession, journey: Journey) -> None:
    """A listed document satisfies the application only after the subject matches."""
    for document_id in tuple(journey.document_ids or ()):
        document = await _owned(session, journey, _parse_id(document_id))
        if not document.subject_matched:
            raise PolicyDenied(
                "document_subject_mismatch",
                "The document subject does not match the applicant.",
            )


def _decode(content_base64: str) -> bytes:
    if not isinstance(content_base64, str) or len(content_base64) > _MAX_ENCODED:
        raise PolicyDenied("document_rejected", "That file cannot be accepted.")
    try:
        return base64.b64decode(content_base64, validate=True)
    except ValueError as exc:
        raise PolicyDenied("document_rejected", "That file cannot be accepted.") from exc


def _parse_id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except (TypeError, ValueError) as exc:
        raise PolicyDenied(
            "documents_invalid",
            "Document ids on the consent are invalid.",
        ) from exc


async def _owned(session: AsyncSession, journey: Journey, document_id: uuid.UUID) -> Document:
    document = await session.get(Document, document_id)
    if document is None or document.journey_id != journey.id or document.user_id != journey.user_id:
        raise PolicyDenied("documents_invalid", "Document ids on the consent are invalid.")
    return document


async def _active_consent(session: AsyncSession, journey: Journey) -> ConsentRecord | None:
    return await session.scalar(
        select(ConsentRecord).where(
            ConsentRecord.journey_id == journey.id,
            ConsentRecord.user_id == journey.user_id,
            ConsentRecord.consumed.is_(False),
            ConsentRecord.consent_status == "active",
        )
    )
