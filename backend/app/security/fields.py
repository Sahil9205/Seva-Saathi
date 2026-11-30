"""Client writes, payment instruments, and answers that need a clearer question."""

from collections.abc import Mapping
from typing import Any

from app.security.errors import PolicyDenied

SERVER_OWNED_FIELDS = frozenset(
    {
        "source",
        "confidence",
        "user_confirmed",
        "validation_status",
        "connector_id",
        "connector_kind",
        "selected_connector",
        "status",
        "journey_state",
        "verification_status",
        "payload_hash",
        "consent_id",
        "official_fee",
        "fee_inr",
        "eligibility",
        "submitted",
    }
)

PAYMENT_INSTRUMENT_FIELDS = frozenset(
    {
        "card_number",
        "card_cvv",
        "card_cvc",
        "card_expiry",
        "cvv",
        "cvc",
        "upi_pin",
        "netbanking_password",
        "payment_otp",
        "payment_password",
    }
)

# A relative's income is not the household total until the citizen says so.
REQUIRED_ATTRIBUTION = {
    "total_family_income": "household_total",
}


def assert_client_payload(payload: Mapping[str, Any]) -> None:
    _reject_owned_keys(payload)
    for key in payload:
        assert_no_payment_instrument(str(key))
    fields = payload.get("fields")
    if fields is None:
        return
    if not isinstance(fields, list):
        raise PolicyDenied("client_payload_rejected", "The fields list is invalid.")
    for item in fields:
        if not isinstance(item, Mapping) or "field_id" not in item:
            raise PolicyDenied("client_payload_rejected", "A field entry is invalid.")
        _reject_owned_keys(item)
        assert_no_payment_instrument(str(item["field_id"]))


def assert_no_payment_instrument(field_id: str) -> None:
    if field_id.lower() in PAYMENT_INSTRUMENT_FIELDS:
        raise PolicyDenied(
            "payment_instrument_rejected",
            "Card numbers, UPI PINs, and banking passwords are not collected.",
        )


def assert_field_attribution(*, field_id: str, attribution: str) -> None:
    required = REQUIRED_ATTRIBUTION.get(field_id)
    if required is not None and attribution != required:
        raise PolicyDenied(
            "clarification_required",
            "This value needs an explicit answer before it can be saved.",
        )


def _reject_owned_keys(payload: Mapping[str, Any]) -> None:
    owned = tuple(sorted(key for key in payload if str(key).lower() in SERVER_OWNED_FIELDS))
    if owned:
        raise PolicyDenied(
            "server_owned_field",
            "Client sent a server-owned field.",
            owned,
        )
