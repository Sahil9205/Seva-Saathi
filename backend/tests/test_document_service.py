import base64
import uuid
from datetime import UTC, date, datetime

import pytest

from app.models.user import User
from app.modules.consent.service import record_consent
from app.modules.documents.service import (
    MAX_DOCUMENT_BYTES,
    assert_documents_matched,
    inspect_upload,
    record_extracted_subject,
    upload_document,
)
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

HASHER = PasswordHasher(rounds=1_000)
TODAY = date(2026, 11, 30)
ORIGIN = "https://edistrict.delhigovt.nic.in"
PDF = b"%PDF-1.4\n"


def test_file_signature_must_match_the_declared_type() -> None:
    media_type, size, digest = inspect_upload("application/pdf", PDF)
    assert media_type == "application/pdf"
    assert size == len(PDF)
    assert len(digest) == 64
    with pytest.raises(PolicyDenied) as wrong:
        inspect_upload("image/jpeg", PDF)
    assert wrong.value.code == "document_rejected"
    with pytest.raises(PolicyDenied):
        inspect_upload("application/pdf", b"%PDF" + b"x" * MAX_DOCUMENT_BYTES)


async def test_subject_match_is_server_side_and_blocks_submit_until_it_passes(db_session) -> None:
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
    with pytest.raises(PolicyDenied) as unverified:
        await upload_document(
            db_session,
            user=user,
            journey_id=uuid.uuid4(),
            media_type="application/pdf",
            content_base64=base64.b64encode(PDF).decode(),
        )
    assert unverified.value.code == "verified_sign_in_required"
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
    document = await upload_document(
        db_session,
        user=user,
        journey_id=journey.id,
        media_type="application/pdf",
        content_base64=base64.b64encode(PDF).decode(),
    )
    assert document.subject_matched is False
    assert not hasattr(document, "content")
    await bind_application(
        db_session,
        user=user,
        journey_id=journey.id,
        answers={"applicant_name": "Asha"},
        document_ids=[str(document.id)],
        consent_text_version="consent-v1",
    )
    with pytest.raises(PolicyDenied) as mismatch:
        await record_extracted_subject(
            db_session,
            user=user,
            journey_id=journey.id,
            document_id=document.id,
            subject_name="Papa Sharma",
        )
    assert mismatch.value.code == "document_subject_mismatch"
    assert document.subject_matched is False
    await record_consent(db_session, user=user, journey_id=journey.id)
    with pytest.raises(PolicyDenied) as blocked:
        await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    assert blocked.value.code == "document_subject_mismatch"
    matched = await record_extracted_subject(
        db_session,
        user=user,
        journey_id=journey.id,
        document_id=document.id,
        subject_name=" asha ",
    )
    assert matched.subject_matched is True
    with pytest.raises(PolicyDenied) as frozen:
        await record_extracted_subject(
            db_session,
            user=user,
            journey_id=journey.id,
            document_id=document.id,
            subject_name="Asha",
        )
    assert frozen.value.code == "document_immutable"
    requested = await request_submit(db_session, user=user, journey_id=journey.id, today=TODAY)
    assert requested.state == "submit_requested"
    await assert_documents_matched(db_session, journey)
