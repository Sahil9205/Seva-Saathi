from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.security.version import POLICY_VERSION


def test_health_exposes_posture_without_secrets() -> None:
    secret = "production-job-secret-at-least-32-chars"
    settings = Settings(
        environment="production",
        mock_connectors_enabled=False,
        guest_submission_enabled=False,
        persist_raw_audio=False,
        data_key_provider="kms",
        redis_url="rediss://:example-password@redis.internal:6379/0",
        job_signing_secret=secret,
        database_url="postgresql+asyncpg://seva:example-password@db.internal:5432/seva",
    )
    response = TestClient(create_app(settings)).get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["policy_version"] == POLICY_VERSION
    assert secret not in response.text
    assert "example-password" not in response.text
    assert "db.internal" not in response.text
