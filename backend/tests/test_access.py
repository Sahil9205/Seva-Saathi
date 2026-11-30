import pytest

from app.security.access import (
    Actor,
    Operation,
    assert_operation_allowed,
    assert_owner,
    assert_worker_scope,
)
from app.security.errors import PolicyDenied


def test_guest_can_draft_but_cannot_submit() -> None:
    guest = Actor(None, is_guest=True, is_authenticated=False, identity_verified=False)
    assert_operation_allowed(guest, Operation.DRAFT)
    with pytest.raises(PolicyDenied):
        assert_operation_allowed(guest, Operation.SUBMIT)


def test_another_users_record_is_rejected() -> None:
    with pytest.raises(PolicyDenied):
        assert_owner(resource_user_id="user-1", actor_user_id="user-2")
    with pytest.raises(PolicyDenied):
        assert_worker_scope(job_user_id="user-2", resource_user_id="user-1", actor_user_id="user-1")
