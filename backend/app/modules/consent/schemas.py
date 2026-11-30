"""Consent confirmation. The body cannot carry a fee, a connector, or a hash."""

import uuid

from pydantic import BaseModel, ConfigDict


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConsentResponse(BaseModel):
    consent_id: uuid.UUID
    binding_hash: str
    consent_status: str
