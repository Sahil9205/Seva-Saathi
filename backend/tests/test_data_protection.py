import pytest

from app.security.data_protection import (
    DataClass,
    DeviceStore,
    SecretKind,
    assert_document_subject,
    assert_processor_approved,
    assert_secret_handling,
    assert_storage_allowed,
    notification_text,
)
from app.security.errors import PolicyDenied


def test_identity_data_stays_out_of_the_cache_and_notifications() -> None:
    with pytest.raises(PolicyDenied):
        assert_storage_allowed(DataClass.IDENTITY, DeviceStore.LOCAL_CACHE, encrypted=True)
    with pytest.raises(PolicyDenied):
        assert_secret_handling(SecretKind.OTP, DeviceStore.SECURE_STORAGE)
    text = notification_text("application_update")
    assert "aadhaar" not in text.lower()
    with pytest.raises(PolicyDenied):
        assert_processor_approved(processor_id="wispr", data_class=DataClass.IDENTITY, approved={})
    with pytest.raises(PolicyDenied):
        assert_document_subject(applicant_name="Rahul Sharma", subject_name="Papa Sharma")
