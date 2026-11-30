"""Journey responses. The create body accepts no official fields."""

import uuid

from pydantic import BaseModel, ConfigDict

from app.models.journey import Journey


class CreateJourneyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JourneyResponse(BaseModel):
    journey_id: uuid.UUID
    service_version: str | None
    destination_origin: str | None
    connector_id: str | None
    fee_inr: int | None
    application_payload_hash: str | None
    document_ids: list[str]
    consent_text_version: str | None


def journey_response(journey: Journey) -> JourneyResponse:
    return JourneyResponse(
        journey_id=journey.id,
        service_version=journey.service_version,
        destination_origin=journey.destination_origin,
        connector_id=journey.connector_id,
        fee_inr=journey.fee_inr,
        application_payload_hash=journey.application_payload_hash,
        document_ids=list(journey.document_ids or []),
        consent_text_version=journey.consent_text_version,
    )
