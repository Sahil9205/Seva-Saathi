from app.security.version import POLICY_VERSION


def test_policy_version_is_explicit() -> None:
    assert POLICY_VERSION == 1
