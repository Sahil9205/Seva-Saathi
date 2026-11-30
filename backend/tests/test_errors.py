from app.security.errors import PolicyDenied


def test_denial_keeps_a_stable_code() -> None:
    denied = PolicyDenied("not_owner", "This record belongs to another account.")
    assert denied.code == "not_owner"
    assert denied.details == ()
