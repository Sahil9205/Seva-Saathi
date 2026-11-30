import pytest

from app.security.errors import PolicyDenied
from app.security.origins import assert_pinned_https_origin, assert_resolved_addresses_public

PINNED = ("https://edistrict.delhigovt.nic.in",)


def test_exact_host_allows_a_path_and_rejects_lookalikes() -> None:
    origin = assert_pinned_https_origin("https://edistrict.delhigovt.nic.in/form", PINNED)
    assert origin == "https://edistrict.delhigovt.nic.in"
    for url in (
        "https://evil.edistrict.delhigovt.nic.in/form",
        "https://edistrict.delhigovt.nic.in.evil.com/form",
        "http://edistrict.delhigovt.nic.in/form",
        "https://127.0.0.1/form",
    ):
        with pytest.raises(PolicyDenied):
            assert_pinned_https_origin(url, PINNED)


def test_shared_and_private_addresses_are_rejected() -> None:
    assert_resolved_addresses_public(("1.1.1.1",))
    for address in ("127.0.0.1", "10.1.1.1", "100.64.0.1", "169.254.169.254"):
        with pytest.raises(PolicyDenied):
            assert_resolved_addresses_public((address,))
