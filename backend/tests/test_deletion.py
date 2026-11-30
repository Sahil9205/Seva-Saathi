import pytest

from app.modules.hardening.deletion import deletion_stores, drill_deletion
from app.security.data_protection import REQUIRED_DELETION_STORES, assert_deletion_plan
from app.security.errors import PolicyDenied


def test_the_deletion_drill_names_every_required_store() -> None:
    drill_deletion()
    assert deletion_stores() == REQUIRED_DELETION_STORES


def test_dropping_a_store_fails_the_deletion_drill() -> None:
    with pytest.raises(PolicyDenied) as denied:
        assert_deletion_plan(deletion_stores() - {"postgres.browser_sessions"})
    assert denied.value.code == "deletion_plan_incomplete"
    assert "postgres.browser_sessions" in denied.value.details
