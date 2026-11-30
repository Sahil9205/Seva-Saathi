"""Submission evidence, retries, and explanations built only from a rule trace."""

from dataclasses import dataclass
from enum import Enum

from app.security.errors import PolicyDenied


class ConnectorKind(Enum):
    OFFICIAL_API = "official_api"
    BROWSER = "browser"
    HANDOFF = "handoff"
    MOCK = "mock"


class Verification(Enum):
    OFFICIAL_RECEIPT = "official_receipt"
    NONE = "none"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class SubmissionEvidence:
    connector_kind: ConnectorKind
    verification: Verification
    reference: str | None


@dataclass(frozen=True)
class RuleTrace:
    service_name: str
    jurisdiction: str
    eligible: bool | None
    reasons: tuple[str, ...]
    required_documents: tuple[str, ...]
    fee_inr: int | None
    verification_status: str
    unknowns: tuple[str, ...]


def assert_can_mark_submitted(evidence: SubmissionEvidence) -> None:
    if evidence.connector_kind in {ConnectorKind.MOCK, ConnectorKind.HANDOFF}:
        raise PolicyDenied(
            "submission_not_official",
            "This result is not an official government submission.",
        )
    if evidence.verification != Verification.OFFICIAL_RECEIPT or not evidence.reference:
        raise PolicyDenied(
            "submission_unverified",
            "Submission needs an official receipt or reference.",
        )


def assert_may_retry_submit(state: str) -> None:
    normalized = state.strip().lower()
    if normalized == "submission_unknown":
        raise PolicyDenied(
            "verify_before_retry",
            "Check the official status before trying again.",
        )
    if normalized in {"submitted", "execution_in_progress", "approved", "rejected"}:
        raise PolicyDenied(
            "submit_already_started",
            "This application can no longer be submitted again.",
        )


def assert_service_version_submittable(
    *,
    verification_status: str,
    age_days: int,
    max_age_days: int,
) -> None:
    if max_age_days < 1 or age_days < 0:
        raise PolicyDenied("service_age_invalid", "The service verification window is invalid.")
    if verification_status != "verified":
        raise PolicyDenied(
            "service_unverified",
            "This service definition is not verified for submission.",
        )
    if age_days > max_age_days:
        raise PolicyDenied(
            "service_stale",
            "This service definition is past its verification window.",
        )


def explanation_from_trace(trace: RuleTrace, *, language: str = "en") -> str:
    if language in {"hi", "hinglish"}:
        return _hindi(trace)
    if language != "en":
        raise PolicyDenied("language_unsupported", "This language has no verified template yet.")
    return _english(trace)


def _english(trace: RuleTrace) -> str:
    if trace.verification_status != "verified":
        return (
            "This information is not verified. "
            "I cannot confirm eligibility, documents, or fees."
        )
    parts = [f"{trace.service_name}, {trace.jurisdiction}."]
    parts.append(_eligibility_sentence(trace, hindi=False))
    if trace.required_documents:
        documents = ", ".join(trace.required_documents)
        parts.append(f"Documents on record: {documents}.")
    parts.append(_fee_sentence(trace, hindi=False))
    parts.extend(f"Still unknown: {item}." for item in trace.unknowns)
    return " ".join(parts)


def _hindi(trace: RuleTrace) -> str:
    if trace.verification_status != "verified":
        return (
            "Yeh jaankari verify nahi hui hai. "
            "Main eligibility, zaroori documents, ya fees confirm nahi kar sakta."
        )
    parts = [f"{trace.service_name}, {trace.jurisdiction}."]
    parts.append(_eligibility_sentence(trace, hindi=True))
    if trace.required_documents:
        documents = ", ".join(trace.required_documents)
        parts.append(f"Recorded documents: {documents}.")
    parts.append(_fee_sentence(trace, hindi=True))
    parts.extend(f"Abhi unknown: {item}." for item in trace.unknowns)
    return " ".join(parts)


def _eligibility_sentence(trace: RuleTrace, *, hindi: bool) -> str:
    if trace.eligible is True:
        return "Recorded rules mark this as eligible."
    if trace.eligible is False:
        reasons = " ".join(trace.reasons)
        prefix = "Recorded rules mark this as not eligible."
        return f"{prefix} {reasons}".strip()
    if hindi:
        return "Eligibility abhi decide nahi hui."
    return "Eligibility is not decided yet."


def _fee_sentence(trace: RuleTrace, *, hindi: bool) -> str:
    if trace.fee_inr is None:
        if hindi:
            return "Official fee record par nahi hai."
        return "The official fee is not on record."
    return f"Official fee on record: {trace.fee_inr} INR."
