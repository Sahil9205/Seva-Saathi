"""Boot configuration. Importing settings in production runs the posture checks."""

from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.security.errors import PolicyDenied
from app.security.posture import LOCAL_DEV_JOB_SECRET, assert_runtime_posture


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: str = "local"
    mock_connectors_enabled: bool = True
    guest_submission_enabled: bool = False
    persist_raw_audio: bool = False
    data_key_provider: str = "local_dev"
    redis_url: SecretStr = Field(
        default=SecretStr("redis://localhost:6379/0"),
        repr=False,
    )
    job_signing_secret: SecretStr = Field(
        default=SecretStr(LOCAL_DEV_JOB_SECRET),
        repr=False,
    )
    database_url: SecretStr = Field(
        default=SecretStr("sqlite+aiosqlite:///./.local/seva.db"),
        repr=False,
    )
    password_rounds: int = 200_000

    @model_validator(mode="after")
    def enforce_posture(self) -> "Settings":
        try:
            assert_runtime_posture(
                environment=self.environment,
                mock_connectors_enabled=self.mock_connectors_enabled,
                guest_submission_enabled=self.guest_submission_enabled,
                persist_raw_audio=self.persist_raw_audio,
                data_key_provider=self.data_key_provider,
                redis_url=self.redis_url.get_secret_value(),
                job_signing_secret=self.job_signing_secret.get_secret_value(),
                database_url=self.database_url.get_secret_value(),
                password_rounds=self.password_rounds,
            )
        except PolicyDenied as exc:
            raise ValueError(exc.message) from exc
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
