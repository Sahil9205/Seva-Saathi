"""Process posture. Unsafe production configuration refuses to boot."""

from urllib.parse import urlparse

from app.security.errors import PolicyDenied

LOCAL_DEV_JOB_SECRET = "local-dev-job-secret-not-for-production"
_LOCAL_REDIS_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})


def assert_runtime_posture(
    *,
    environment: str,
    mock_connectors_enabled: bool,
    guest_submission_enabled: bool,
    persist_raw_audio: bool,
    data_key_provider: str,
    redis_url: str,
    job_signing_secret: str,
    database_url: str,
    password_rounds: int,
) -> None:
    if environment not in {"local", "test", "production"}:
        raise PolicyDenied("environment_invalid", "The environment name is invalid.")
    if guest_submission_enabled:
        raise PolicyDenied(
            "guest_submission_forbidden",
            "Guest accounts cannot submit applications.",
        )
    if persist_raw_audio:
        raise PolicyDenied(
            "raw_audio_persistence_forbidden",
            "Raw voice audio is not stored.",
        )
    if environment == "production":
        if mock_connectors_enabled:
            raise PolicyDenied(
                "mock_forbidden",
                "Mock connectors cannot be enabled in production.",
            )
        if data_key_provider != "kms":
            raise PolicyDenied(
                "kms_required",
                "Production data keys must come from a KMS.",
            )
        assert_redis_url(redis_url, production=True)
        assert_job_secret(job_signing_secret, production=True)
        assert_database_url(database_url, production=True)
        assert_password_rounds(password_rounds, production=True)
        return
    if data_key_provider not in {"local_dev", "kms"}:
        raise PolicyDenied("data_key_provider_invalid", "The data key provider is unknown.")
    assert_redis_url(redis_url, production=False)
    assert_job_secret(job_signing_secret, production=False)
    assert_database_url(database_url, production=False)
    assert_password_rounds(password_rounds, production=False)


def assert_job_secret(secret: str, *, production: bool) -> None:
    if len(secret) < 16:
        raise PolicyDenied("job_secret_rejected", "The job signing secret does not meet policy.")
    if production and (len(secret) < 32 or secret == LOCAL_DEV_JOB_SECRET):
        raise PolicyDenied("job_secret_rejected", "The job signing secret does not meet policy.")


def assert_redis_url(url: str, *, production: bool) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"redis", "rediss"} or not host:
        raise PolicyDenied("redis_url_rejected", "Redis URL does not meet the environment policy.")
    if not production:
        return
    if parsed.scheme != "rediss" or not parsed.password or host in _LOCAL_REDIS_HOSTS:
        raise PolicyDenied("redis_url_rejected", "Redis URL does not meet the environment policy.")


def assert_database_url(url: str, *, production: bool) -> None:
    if not isinstance(url, str) or not url or url.strip() != url:
        raise PolicyDenied(
            "database_url_rejected",
            "Database URL does not meet the environment policy.",
        )
    parsed = urlparse(url)
    if production:
        weak = {"password", "postgres", "seva", "secret"}
        if (
            parsed.scheme != "postgresql+asyncpg"
            or not parsed.hostname
            or not parsed.password
            or parsed.password in weak
        ):
            raise PolicyDenied(
                "database_url_rejected",
                "Database URL does not meet the environment policy.",
            )
        return
    if url.startswith("sqlite+aiosqlite://"):
        return
    if parsed.scheme == "postgresql+asyncpg" and parsed.hostname:
        return
    raise PolicyDenied(
        "database_url_rejected",
        "Database URL does not meet the environment policy.",
    )


def assert_password_rounds(rounds: int, *, production: bool) -> None:
    if type(rounds) is not int or rounds < 1_000:
        raise PolicyDenied(
            "password_rounds_rejected",
            "Password hashing does not meet the environment policy.",
        )
    if production and rounds < 200_000:
        raise PolicyDenied(
            "password_rounds_rejected",
            "Password hashing does not meet the environment policy.",
        )


def assert_portal_quota(*, used: int, limit: int) -> None:
    if limit < 1 or used < 0:
        raise PolicyDenied("quota_invalid", "The portal quota is invalid.")
    if used >= limit:
        raise PolicyDenied(
            "portal_quota_exceeded",
            "The portal quota for this account is exhausted.",
        )
