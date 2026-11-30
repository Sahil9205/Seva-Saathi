"""Redaction used before logs, page observations, and telemetry."""

import logging
import re
from collections.abc import Mapping
from typing import Any

_AADHAAR = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")

_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "passwd",
        "otp",
        "pin",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "authorization",
        "cookie",
        "set_cookie",
        "aadhaar",
        "aadhaar_number",
        "document_text",
        "transcript",
        "raw_audio",
        "cvv",
        "upi_pin",
        "card_number",
        "session",
        "api_key",
        "job_signing_secret",
        "redis_url",
    }
)


def sensitive_key(key: str) -> bool:
    normalized = key.lower().replace("-", "_")
    return (
        normalized in _SENSITIVE_KEYS
        or normalized.endswith("_token")
        or normalized.endswith("_otp")
        or "password" in normalized
        or "secret" in normalized
    )


def has_sensitive_text(value: str) -> bool:
    return _AADHAAR.search(value) is not None or _JWT.search(value) is not None


def redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): "[redacted]" if sensitive_key(str(key)) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact(item) for item in value)
    if isinstance(value, str):
        redacted = _AADHAAR.sub("[redacted-id]", value)
        return _JWT.sub("[redacted-token]", redacted)
    return value


def redact_page_observation(text: str) -> str:
    redacted = redact(text)
    if not isinstance(redacted, str):
        return "[redacted]"
    return redacted


def safe_log_fields(fields: Mapping[str, Any]) -> dict[str, Any]:
    redacted = redact(dict(fields))
    if not isinstance(redacted, dict):
        return {}
    return redacted


class RedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        rendered = super().format(record)
        redacted = redact(rendered)
        return redacted if isinstance(redacted, str) else rendered
