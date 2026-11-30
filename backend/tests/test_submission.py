import pytest

from app.security.errors import PolicyDenied
from app.security.submission import (
    ConnectorKind,
    RuleTrace,
    SubmissionEvidence,
    Verification,
    assert_can_mark_submitted,
    assert_may_retry_submit,
    assert_service_version_submittable,
    explanation_from_trace,
)


def test_mock_evidence_cannot_mark_submitted() -> None:
    with pytest.raises(PolicyDenied):
        assert_can_mark_submitted(
            SubmissionEvidence(ConnectorKind.MOCK, Verification.OFFICIAL_RECEIPT, "DL-1")
        )
    assert_can_mark_submitted(
        SubmissionEvidence(ConnectorKind.OFFICIAL_API, Verification.OFFICIAL_RECEIPT, "DL-1")
    )


def test_stale_or_unverified_service_cannot_be_submitted() -> None:
    assert_service_version_submittable(
        verification_status="verified",
        age_days=1,
        max_age_days=30,
    )
    with pytest.raises(PolicyDenied) as unverified:
        assert_service_version_submittable(
            verification_status="draft",
            age_days=1,
            max_age_days=30,
        )
    assert unverified.value.code == "service_unverified"
    with pytest.raises(PolicyDenied) as stale:
        assert_service_version_submittable(
            verification_status="verified",
            age_days=31,
            max_age_days=30,
        )
    assert stale.value.code == "service_stale"


def test_unknown_submission_is_not_retried() -> None:
    with pytest.raises(PolicyDenied) as denied:
        assert_may_retry_submit("Submission_Unknown")
    assert denied.value.code == "verify_before_retry"


def test_unverified_trace_does_not_speak_a_fee() -> None:
    spoken = explanation_from_trace(
        RuleTrace(
            service_name="Income Certificate",
            jurisdiction="Delhi",
            eligible=True,
            reasons=(),
            required_documents=("ZZZ-DOC",),
            fee_inr=75,
            verification_status="draft",
            unknowns=(),
        ),
        language="hi",
    )
    assert "ZZZ-DOC" not in spoken
    assert "75" not in spoken
