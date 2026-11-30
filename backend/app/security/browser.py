"""Restricted browser and WebView actions.

The model may propose an action from this vocabulary. The executor calls
assert_browser_action before anything runs. There is no script action.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from app.security.errors import PolicyDenied
from app.security.origins import assert_pinned_https_origin

CREDENTIAL_INPUT_TYPES = frozenset({"password", "hidden", "otp", "captcha"})
CREDENTIAL_FIELD_MARKERS = ("password", "passwd", "otp", "captcha", "upi_pin", "cvv", "cvc")

WEBVIEW_FLAGS = {
    "allow_file_access": False,
    "allow_universal_access_from_file_urls": False,
    "allow_content_access": False,
    "javascript_can_open_windows_automatically": False,
    "third_party_cookies": False,
    "mixed_content_allowed": False,
    "javascript_bridge_enabled": False,
}


class BrowserAction(Enum):
    NAVIGATE = "navigate"
    INSPECT_PAGE = "inspect_page"
    FILL_FIELD = "fill_field"
    SELECT_OPTION = "select_option"
    CLICK_BUTTON = "click_button"
    UPLOAD_DOCUMENT = "upload_document"
    WAIT_FOR_ELEMENT = "wait_for_element"
    READ_VALIDATION_ERRORS = "read_validation_errors"
    VERIFY_FIELD_VALUE = "verify_field_value"
    CAPTURE_SUBMISSION_EVIDENCE = "capture_submission_evidence"


_REDACTED_ACTIONS = frozenset(
    {
        BrowserAction.INSPECT_PAGE,
        BrowserAction.READ_VALIDATION_ERRORS,
        BrowserAction.CAPTURE_SUBMISSION_EVIDENCE,
    }
)
_FIELD_ACTIONS = frozenset(
    {
        BrowserAction.FILL_FIELD,
        BrowserAction.SELECT_OPTION,
        BrowserAction.VERIFY_FIELD_VALUE,
    }
)


@dataclass(frozen=True)
class ActionClearance:
    action: BrowserAction
    requires_redaction: bool


def assert_webview_configuration(flags: Mapping[str, bool]) -> None:
    missing = tuple(
        name for name, expected in WEBVIEW_FLAGS.items() if flags.get(name) is not expected
    )
    if missing:
        raise PolicyDenied(
            "webview_configuration_rejected",
            "WebView configuration violates policy.",
            missing,
        )


def assert_browser_action(
    action: BrowserAction,
    *,
    pinned_origins: Sequence[str],
    current_origin: str,
    target_url: str | None = None,
    field_id: str | None = None,
    input_type: str | None = None,
    allowed_field_ids: Sequence[str] = (),
    allowed_control_ids: Sequence[str] = (),
    submission_control_ids: Sequence[str] = (),
    target_id: str | None = None,
    user_consented: bool = False,
    document_share_consented: bool = False,
) -> ActionClearance:
    if type(action) is not BrowserAction:
        raise PolicyDenied(
            "browser_action_rejected",
            "That browser action is not in the allowed vocabulary.",
        )
    assert_pinned_https_origin(current_origin, pinned_origins)
    if action == BrowserAction.NAVIGATE:
        if not target_url:
            raise PolicyDenied("browser_action_rejected", "Navigation needs a target URL.")
        assert_pinned_https_origin(target_url, pinned_origins)
    if action in _FIELD_ACTIONS:
        _assert_form_field(field_id, input_type, allowed_field_ids)
    if action == BrowserAction.CLICK_BUTTON:
        _assert_click_target(
            target_id,
            allowed_control_ids,
            submission_control_ids,
            user_consented=user_consented,
        )
    if action == BrowserAction.UPLOAD_DOCUMENT and not document_share_consented:
        raise PolicyDenied(
            "consent_required",
            "Document upload needs separate consent to share that document.",
        )
    return ActionClearance(action=action, requires_redaction=action in _REDACTED_ACTIONS)


def _assert_click_target(
    target_id: str | None,
    allowed_control_ids: Sequence[str],
    submission_control_ids: Sequence[str],
    *,
    user_consented: bool,
) -> None:
    if not target_id:
        raise PolicyDenied(
            "browser_action_rejected",
            "The click target is not on the portal profile.",
        )
    if target_id in submission_control_ids:
        if not user_consented:
            raise PolicyDenied(
                "consent_required",
                "Submission controls stay disabled until consent is recorded.",
            )
        return
    if target_id not in allowed_control_ids:
        raise PolicyDenied(
            "browser_action_rejected",
            "The click target is not on the portal profile.",
        )


def _assert_form_field(
    field_id: str | None,
    input_type: str | None,
    allowed_field_ids: Sequence[str],
) -> None:
    if not field_id or field_id not in allowed_field_ids:
        raise PolicyDenied("browser_action_rejected", "That field is not on the portal profile.")
    normalized = field_id.lower()
    if any(marker in normalized for marker in CREDENTIAL_FIELD_MARKERS):
        raise PolicyDenied(
            "credential_field_blocked",
            "Password, OTP, and payment fields stay with the user.",
        )
    if input_type is not None and input_type.lower() in CREDENTIAL_INPUT_TYPES:
        raise PolicyDenied(
            "credential_field_blocked",
            "Password, OTP, and payment fields stay with the user.",
        )
