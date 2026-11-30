"""Audit events carry codes and hashes, not personal values."""

import re
from collections.abc import Mapping
from typing import Any

from app.security.errors import PolicyDenied
from app.security.redaction import has_sensitive_text

ALLOWED_AUDIT_DETAIL_KEYS = frozenset(
    {
        "field_id",
        "document_id",
        "connector_id",
        "outcome",
        "payload_hash",
        "service_id",
        "operation",
        "origin",
        "reason_code",
    }
)

_OPERATION = re.compile(r"^[a-z0-9_.:-]{1,80}$")


def build_audit_event(
    *,
    user_id: str,
    journey_id: str | None,
    operation: str,
    details: Mapping[str, Any],
) -> dict[str, Any]:
    if not user_id or not _OPERATION.fullmatch(operation):
        raise PolicyDenied("audit_rejected", "The audit event is invalid.")
    cleaned: dict[str, str | int] = {}
    for key, value in details.items():
        normalized = str(key).lower()
        if normalized not in ALLOWED_AUDIT_DETAIL_KEYS:
            raise PolicyDenied("audit_detail_rejected", "That audit detail is not allowed.")
        if type(value) not in (str, int):
            raise PolicyDenied("audit_value_rejected", "That audit value is not allowed.")
        if isinstance(value, str) and has_sensitive_text(value):
            raise PolicyDenied("audit_value_rejected", "That audit value is not allowed.")
        cleaned[normalized] = value
    return {
        "user_id": user_id,
        "journey_id": journey_id,
        "operation": operation,
        "details": cleaned,
    }
