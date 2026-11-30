import pytest

from app.security.errors import PolicyDenied
from app.security.fields import assert_client_payload, assert_field_attribution


def test_client_cannot_confirm_its_own_fields() -> None:
    with pytest.raises(PolicyDenied) as owned:
        assert_client_payload({"user_confirmed": True})
    assert owned.value.code == "server_owned_field"
    with pytest.raises(PolicyDenied) as income:
        assert_field_attribution(field_id="total_family_income", attribution="household_member")
    assert income.value.code == "clarification_required"
