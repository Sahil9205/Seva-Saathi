"""The phone may speak only the sentence built from the server's rule trace.

Hearing is text from the phone's own speech recognizer. Audio is not accepted
and the transcript is not stored. It does not change the journey.
"""

import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.journey import Journey
from app.models.user import User
from app.modules.common.errors import ResourceNotFound
from app.modules.journeys.service import get_journey
from app.modules.registry.service import load_service_version, require_submittable
from app.security.errors import PolicyDenied
from app.security.submission import RuleTrace, explanation_from_trace

LISTENER = "device_speech"
SPEAKER = "server_sentence"
_MAX_TRANSCRIPT = 400


class HeardTurn:
    def __init__(self, *, heard: str, card: "ConversationCard") -> None:
        self.heard = heard
        self.card = card
        self.acted = False
        self.listener = LISTENER
        self.speaker = SPEAKER


def normalize_transcript(transcript: str) -> str:
    if not isinstance(transcript, str):
        raise PolicyDenied("client_payload_rejected", "Send the words you said, not an audio file.")
    cleaned = " ".join(transcript.split())
    if not cleaned or len(cleaned) > _MAX_TRANSCRIPT:
        raise PolicyDenied("client_payload_rejected", "Send the words you said, not an audio file.")
    if any(ord(char) < 32 or ord(char) == 127 for char in cleaned):
        raise PolicyDenied("client_payload_rejected", "Send the words you said, not an audio file.")
    if cleaned.lower().startswith("data:audio") or "base64," in cleaned.lower():
        raise PolicyDenied("client_payload_rejected", "Send the words you said, not an audio file.")
    return cleaned


async def hear_transcript(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    today: date,
    transcript: str,
    language: str = "hi",
) -> HeardTurn:
    """Accept words only. The spoken reply is still the server sentence."""
    heard = normalize_transcript(transcript)
    card = await explain_journey(
        session,
        user=user,
        journey_id=journey_id,
        today=today,
        language=language,
    )
    return HeardTurn(heard=heard, card=card)


class ConversationCard:
    def __init__(
        self,
        *,
        spoken: str,
        state: str,
        display_name: str | None,
        jurisdiction: str | None,
        fee_inr: int | None,
        submission_reference: str | None,
    ) -> None:
        self.spoken = spoken
        self.state = state
        self.display_name = display_name
        self.jurisdiction = jurisdiction
        self.fee_inr = fee_inr
        self.submission_reference = submission_reference


async def explain_journey(
    session: AsyncSession,
    *,
    user: User,
    journey_id: uuid.UUID,
    today: date,
    language: str = "en",
) -> ConversationCard:
    journey = await get_journey(session, user=user, journey_id=journey_id)
    trace, display_name, jurisdiction, fee = await _trace(session, journey, today)
    return ConversationCard(
        spoken=explanation_from_trace(trace, language=language),
        state=journey.state,
        display_name=display_name,
        jurisdiction=jurisdiction,
        fee_inr=fee,
        submission_reference=journey.submission_reference,
    )


async def _trace(
    session: AsyncSession,
    journey: Journey,
    today: date,
) -> tuple[RuleTrace, str | None, str | None, int | None]:
    unverified = RuleTrace(
        service_name="This service",
        jurisdiction="",
        eligible=None,
        reasons=(),
        required_documents=(),
        fee_inr=None,
        verification_status="draft",
        unknowns=(),
    )
    service_version = journey.service_version
    if not service_version or service_version.count("@") != 1:
        return unverified, None, None, None
    service_id, version = service_version.split("@", 1)
    try:
        row = await load_service_version(session, service_id, version)
        require_submittable(row, today)
    except (PolicyDenied, ResourceNotFound):
        return unverified, None, None, None
    return (
        RuleTrace(
            service_name=row.display_name,
            jurisdiction=row.jurisdiction,
            eligible=None,
            reasons=(),
            required_documents=tuple(journey.document_ids or ()),
            fee_inr=journey.fee_inr,
            verification_status="verified",
            unknowns=(),
        ),
        row.display_name,
        row.jurisdiction,
        journey.fee_inr,
    )
