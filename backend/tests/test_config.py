import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.security.posture import LOCAL_DEV_JOB_SECRET


def _production(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "environment": "production",
        "mock_connectors_enabled": False,
        "guest_submission_enabled": False,
        "persist_raw_audio": False,
        "data_key_provider": "kms",
        "redis_url": "rediss://:example-password@redis.internal:6379/0",
        "job_signing_secret": "production-job-secret-at-least-32-chars",
        "database_url": "postgresql+asyncpg://seva:example-password@db.internal:5432/seva",
    }
    values.update(overrides)
    return values


def test_local_settings_hide_the_database_url() -> None:
    settings = Settings()
    assert settings.database_url.get_secret_value() not in repr(settings)


def test_production_refuses_unsafe_posture() -> None:
    Settings(**_production())
    unsafe = (
        {"mock_connectors_enabled": True},
        {"database_url": "sqlite+aiosqlite:///./.local/seva.db"},
        {"password_rounds": 1_000},
        {"job_signing_secret": LOCAL_DEV_JOB_SECRET},
    )
    for override in unsafe:
        with pytest.raises(ValidationError):
            Settings(**_production(**override))
