import pytest

from app.security.consent import assert_consent_usable, consent_binding_hash, idempotency_key
from app.security.errors import PolicyDenied

BINDING = {
    "user_id": "user-1",
    "journey_id": "journey-1",
    "application_id": "application-1",
    "service_version": "income-v1",
    "operation": "submit",
    "destination_origin": "https://edistrict.delhigovt.nic.in",
    "connector_id": "delhi-api",
    "fee_inr": 0,
    "application_payload_hash": "abc",
    "document_ids": ("doc-b", "doc-a"),
    "consent_text_version": "consent-v1",
}


def test_fee_change_invalidates_consent() -> None:
    original = consent_binding_hash(**BINDING)
    changed = consent_binding_hash(**{**BINDING, "fee_inr": 50})
    assert original != changed
    with pytest.raises(PolicyDenied) as mismatch:
        assert_consent_usable(
            consent_status="active",
            binding_hash=original,
            current_hash=changed,
            consumed=False,
        )
    assert mismatch.value.code == "consent_payload_mismatch"


def test_idempotency_key_changes_with_the_user() -> None:
    first = idempotency_key(user_id="user-1", operation="submit", payload_hash="abc")
    second = idempotency_key(user_id="user-2", operation="submit", payload_hash="abc")
    assert first != second
