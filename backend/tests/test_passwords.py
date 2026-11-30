import pytest

from app.modules.identity.passwords import PasswordHasher, validate_password
from app.security.errors import PolicyDenied


def test_hash_verifies_and_hides_the_password() -> None:
    hasher = PasswordHasher(rounds=1_000)
    stored = hasher.hash("a-long-password")
    assert "a-long-password" not in stored
    assert hasher.verify("a-long-password", stored)
    assert not hasher.verify("a-long-password-x", stored)


def test_short_password_is_rejected() -> None:
    with pytest.raises(PolicyDenied) as denied:
        validate_password("short")
    assert denied.value.code == "password_rejected"
