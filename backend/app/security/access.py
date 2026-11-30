"""Who may act on a journey, a document, or a background job."""

import hashlib
import hmac
from dataclasses import dataclass
from enum import Enum

from app.security.errors import PolicyDenied


class Operation(Enum):
    DRAFT = "draft"
    UPLOAD_DOCUMENT = "upload_document"
    SHARE_DOCUMENT = "share_document"
    START_BROWSER = "start_browser"
    SUBMIT = "submit"
    PAY = "pay"


@dataclass(frozen=True)
class Actor:
    user_id: str | None
    is_guest: bool
    is_authenticated: bool
    identity_verified: bool


def assert_operation_allowed(actor: Actor, operation: Operation) -> None:
    if operation == Operation.PAY:
        raise PolicyDenied(
            "payment_not_collected",
            "SevaSaathi does not collect payment instruments.",
        )
    if operation == Operation.DRAFT:
        return
    verified = actor.is_authenticated and actor.identity_verified and bool(actor.user_id)
    if actor.is_guest or not verified:
        raise PolicyDenied(
            "verified_sign_in_required",
            "A verified account is required before documents, browser sessions, or submission.",
        )


def assert_owner(*, resource_user_id: str, actor_user_id: str) -> None:
    if not resource_user_id or not actor_user_id or resource_user_id != actor_user_id:
        raise PolicyDenied("not_owner", "This record belongs to another account.")


def assert_worker_scope(*, job_user_id: str, resource_user_id: str, actor_user_id: str) -> None:
    """A queued job keeps the caller's identity and is checked again at execution."""
    assert_owner(resource_user_id=resource_user_id, actor_user_id=job_user_id)
    assert_owner(resource_user_id=resource_user_id, actor_user_id=actor_user_id)


def assert_session_binding(
    *,
    session_user_id: str,
    session_journey_id: str,
    actor_user_id: str,
    journey_id: str,
) -> None:
    if not all((session_user_id, session_journey_id, actor_user_id, journey_id)):
        raise PolicyDenied(
            "session_binding_failed",
            "Browser session does not belong to this user and journey.",
        )
    if session_user_id != actor_user_id or session_journey_id != journey_id:
        raise PolicyDenied(
            "session_binding_failed",
            "Browser session does not belong to this user and journey.",
        )


def sign_job(*, secret: str, user_id: str, operation: str, payload_hash: str) -> str:
    if len(secret) < 16 or not user_id or not operation or not payload_hash:
        raise PolicyDenied("job_signature_invalid", "The job signature is invalid.")
    message = f"{user_id}|{operation}|{payload_hash}".encode()
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def assert_job_signature(
    *,
    secret: str,
    user_id: str,
    operation: str,
    payload_hash: str,
    signature: str,
) -> None:
    expected = sign_job(
        secret=secret,
        user_id=user_id,
        operation=operation,
        payload_hash=payload_hash,
    )
    if not signature or not hmac.compare_digest(expected, signature):
        raise PolicyDenied("job_signature_invalid", "The job signature is invalid.")
