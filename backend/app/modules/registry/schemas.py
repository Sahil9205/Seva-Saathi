"""Public catalogue fields. Source, connector, and origin are not in this model."""

from pydantic import BaseModel, ConfigDict


class ServiceVersionResponse(BaseModel):
    service_id: str
    version: str
    display_name: str
    jurisdiction: str
    verification_status: str
    submittable: bool
    fee_inr: int | None


class ServiceListResponse(BaseModel):
    services: list[ServiceVersionResponse]


class SelectServiceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_id: str
    version: str
