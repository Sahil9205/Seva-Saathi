import pytest

from app.security.errors import PolicyDenied
from app.security.posture import assert_portal_quota, assert_redis_url, assert_runtime_posture


def _posture(**overrides: object) -> dict[str, object]:
    values: dict[str, object] = {
        "environment": "local",
        "mock_connectors_enabled": True,
        "guest_submission_enabled": False,
        "persist_raw_audio": False,
        "data_key_provider": "local_dev",
        "redis_url": "redis://localhost:6379/0",
        "job_signing_secret": "local-dev-job-secret-not-for-production",
        "database_url": "sqlite+aiosqlite:///./.local/seva.db",
        "password_rounds": 200_000,
    }
    values.update(overrides)
    return values


def test_local_posture_accepts_the_development_defaults() -> None:
    assert_runtime_posture(**_posture())


def test_guest_submission_and_raw_audio_are_refused_in_every_environment() -> None:
    with pytest.raises(PolicyDenied) as guest:
        assert_runtime_posture(**_posture(guest_submission_enabled=True))
    assert guest.value.code == "guest_submission_forbidden"
    with pytest.raises(PolicyDenied) as audio:
        assert_runtime_posture(**_posture(persist_raw_audio=True))
    assert audio.value.code == "raw_audio_persistence_forbidden"


def test_production_posture_requires_kms_tls_and_a_real_database() -> None:
    assert_runtime_posture(
        **_posture(
            environment="production",
            mock_connectors_enabled=False,
            data_key_provider="kms",
            redis_url="rediss://:example-password@redis.internal:6379/0",
            job_signing_secret="production-job-secret-at-least-32-chars",
            database_url="postgresql+asyncpg://seva:example-password@db.internal:5432/seva",
            password_rounds=200_000,
        )
    )
    with pytest.raises(PolicyDenied):
        assert_runtime_posture(
            **_posture(
                environment="production",
                database_url="sqlite+aiosqlite:///./.local/seva.db",
            )
        )


def test_redis_and_portal_quota() -> None:
    assert_redis_url("redis://localhost:6379/0", production=False)
    with pytest.raises(PolicyDenied):
        assert_redis_url("redis://:password@redis.internal:6379/0", production=True)
    assert_portal_quota(used=2, limit=3)
    with pytest.raises(PolicyDenied) as quota:
        assert_portal_quota(used=3, limit=3)
    assert quota.value.code == "portal_quota_exceeded"
