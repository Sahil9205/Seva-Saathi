"""Liveness. The body lists posture flags and never lists secrets."""

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.security.version import POLICY_VERSION

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    environment: str
    mock_connectors_enabled: bool
    guest_submission_enabled: bool
    persist_raw_audio: bool
    data_key_provider: str
    policy_version: int


@router.get("/api/v1/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        environment=settings.environment,
        mock_connectors_enabled=settings.mock_connectors_enabled,
        guest_submission_enabled=settings.guest_submission_enabled,
        persist_raw_audio=settings.persist_raw_audio,
        data_key_provider=settings.data_key_provider,
        policy_version=POLICY_VERSION,
    )
