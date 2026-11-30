import pytest

from app.security.audit import build_audit_event
from app.security.errors import PolicyDenied


def test_audit_rejects_an_identity_number() -> None:
    with pytest.raises(PolicyDenied):
        build_audit_event(
            user_id="user-1",
            journey_id=None,
            operation="field_changed",
            details={"outcome": "9999 9999 9999"},
        )
