import pytest

from app.security.browser import (
    WEBVIEW_FLAGS,
    BrowserAction,
    assert_browser_action,
    assert_webview_configuration,
)
from app.security.errors import PolicyDenied

PINNED = ("https://edistrict.delhigovt.nic.in",)
CURRENT = "https://edistrict.delhigovt.nic.in"


def test_credential_fields_and_unknown_actions_are_blocked() -> None:
    with pytest.raises(PolicyDenied) as blocked:
        assert_browser_action(
            BrowserAction.FILL_FIELD,
            pinned_origins=PINNED,
            current_origin=CURRENT,
            field_id="applicant_otp",
            allowed_field_ids=("applicant_otp",),
        )
    assert blocked.value.code == "credential_field_blocked"
    with pytest.raises(PolicyDenied):
        assert_browser_action(
            "evaluate_script",  # type: ignore[arg-type]
            pinned_origins=PINNED,
            current_origin=CURRENT,
        )


def test_submit_click_requires_consent() -> None:
    with pytest.raises(PolicyDenied) as denied:
        assert_browser_action(
            BrowserAction.CLICK_BUTTON,
            pinned_origins=PINNED,
            current_origin=CURRENT,
            target_id="final_submit",
            submission_control_ids=("final_submit",),
        )
    assert denied.value.code == "consent_required"


def test_webview_flags_are_locked() -> None:
    assert_webview_configuration(WEBVIEW_FLAGS)
    weakened = dict(WEBVIEW_FLAGS)
    weakened["allow_file_access"] = True
    with pytest.raises(PolicyDenied):
        assert_webview_configuration(weakened)
