"""Consent is bound to the exact application payload.

A later field edit, fee change, connector change, or destination change
produces a different hash. The old consent cannot be reused.
"""

import hashlib
import hmac
import json
from collections.abc import Mapping, Sequence
from typing import Any

from app.security.errors import PolicyDenied


def canonical_hash(body: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def consent_binding_hash(
    *,
    user_id: str,
    journey_id: str,
    application_id: str,
    service_version: str,
    operation: str,
    destination_origin: str,
    connector_id: str,
    fee_inr: int | None,
    application_payload_hash: str,
    document_ids: Sequence[str],
    consent_text_version: str,
) -> str:
    if not all(
        (
            user_id,
            journey_id,
            application_id,
            service_version,
            operation,
            destination_origin,
            connector_id,
            application_payload_hash,
            consent_text_version,
        )
    ):
        raise PolicyDenied("consent_invalid", "Consent is missing a required binding field.")
    if type(fee_inr) is not int and fee_inr is not None:
        raise PolicyDenied("fee_invalid", "The official fee must be a whole number of rupees.")
    if isinstance(fee_inr, int) and fee_inr < 0:
        raise PolicyDenied("fee_invalid", "The official fee must be a whole number of rupees.")
    documents = tuple(document_ids)
    if any(not isinstance(item, str) or not item for item in documents):
        raise PolicyDenied("documents_invalid", "Document ids on the consent are invalid.")
    if len(set(documents)) != len(documents):
        raise PolicyDenied("documents_invalid", "Document ids on the consent are invalid.")
    return canonical_hash(
        {
            "v": 1,
            "user_id": user_id,
            "journey_id": journey_id,
            "application_id": application_id,
            "service_version": service_version,
            "operation": operation,
            "destination_origin": destination_origin,
            "connector_id": connector_id,
            "fee_inr": fee_inr,
            "application_payload_hash": application_payload_hash,
            "document_ids": sorted(documents),
            "consent_text_version": consent_text_version,
        }
    )


def assert_consent_usable(
    *,
    consent_status: str,
    binding_hash: str,
    current_hash: str,
    consumed: bool,
) -> None:
    if consumed or consent_status != "active":
        raise PolicyDenied("consent_not_usable", "This consent can no longer be used.")
    if not _same_text(binding_hash, current_hash):
        raise PolicyDenied(
            "consent_payload_mismatch",
            "The application changed after the citizen gave consent.",
        )


def _same_text(left: str, right: str) -> bool:
    if not left or not right or len(left) != len(right):
        return False
    return hmac.compare_digest(left, right)


def idempotency_key(*, user_id: str, operation: str, payload_hash: str) -> str:
    if not user_id or not operation or not payload_hash:
        raise PolicyDenied("idempotency_invalid", "Idempotency material is incomplete.")
    material = f"{user_id}|{operation}|{payload_hash}".encode()
    return hashlib.sha256(material).hexdigest()


def assert_same_payload(*, stored_payload_hash: str, new_payload_hash: str) -> None:
    if not _same_text(stored_payload_hash, new_payload_hash):
        raise PolicyDenied(
            "idempotency_conflict",
            "This operation was already used with a different application.",
        )
