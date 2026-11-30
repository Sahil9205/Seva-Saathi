"""Data classes, device storage, processors, deletion, and document subject match."""

import unicodedata
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from enum import Enum

from app.security.errors import PolicyDenied


class DataClass(Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    SENSITIVE = "sensitive"
    IDENTITY = "identity"
    SECRET = "secret"


class DeviceStore(Enum):
    SECURE_STORAGE = "secure_storage"
    LOCAL_CACHE = "local_cache"
    LOG = "log"
    PUSH = "push"
    THIRD_PARTY = "third_party"


class SecretKind(Enum):
    ACCESS_TOKEN = "access_token"
    OTP = "otp"
    PASSWORD = "password"
    SESSION_COOKIE = "session_cookie"


PUBLIC_FIELD_IDS = frozenset({"service_id", "language"})
IDENTITY_FIELD_IDS = frozenset(
    {
        "aadhaar",
        "aadhaar_number",
        "virtual_id",
        "document_image",
        "document_text",
        "income",
        "total_family_income",
        "raw_audio",
        "date_of_birth",
        "account_number",
        "address",
    }
)
SECRET_FIELD_IDS = frozenset(
    {
        "password",
        "otp",
        "access_token",
        "refresh_token",
        "session_cookie",
        "api_key",
    }
)

# Personal values are erased. Hash-only consent and audit rows may remain so a
# past authorization can still be proven. Counsel sets the retention period.
REQUIRED_DELETION_STORES = frozenset(
    {
        "postgres.users",
        "postgres.profiles",
        "postgres.journeys",
        "postgres.applications",
        "postgres.application_fields",
        "postgres.documents",
        "postgres.document_extractions",
        "postgres.checkpoints",
        "postgres.browser_sessions",
        "postgres.notifications",
        "object_storage.documents",
        "object_storage.evidence",
        "redis.session_state",
        "qdrant.user_chunks",
        "device.local_cache",
        "device.secure_storage",
        "telemetry.export",
    }
)

NOTIFICATIONS = {
    "application_update": "You have an update on your SevaSaathi application.",
    "action_needed": "SevaSaathi needs you to open the app.",
}


def classify_field(field_id: str) -> DataClass:
    normalized = field_id.lower()
    if normalized in SECRET_FIELD_IDS:
        return DataClass.SECRET
    if normalized in IDENTITY_FIELD_IDS:
        return DataClass.IDENTITY
    if normalized in PUBLIC_FIELD_IDS:
        return DataClass.PUBLIC
    return DataClass.SENSITIVE


def assert_storage_allowed(
    data_class: DataClass,
    store: DeviceStore,
    *,
    encrypted: bool = False,
) -> None:
    if store == DeviceStore.THIRD_PARTY:
        raise PolicyDenied(
            "processor_path_required",
            "Third-party transfer uses the processor approval check.",
        )
    if store == DeviceStore.PUSH and data_class != DataClass.PUBLIC:
        raise PolicyDenied(
            "sensitive_storage_denied",
            "Notifications use fixed text, not stored application data.",
        )
    if data_class == DataClass.SECRET:
        raise PolicyDenied("secret_storage_denied", "Use the secret handling rule for credentials.")
    if data_class == DataClass.IDENTITY:
        if store == DeviceStore.SECURE_STORAGE and encrypted:
            return
        raise PolicyDenied(
            "identity_storage_denied",
            "Identity data stays in encrypted secure storage.",
        )
    if data_class == DataClass.SENSITIVE:
        if not encrypted or store in {DeviceStore.LOG, DeviceStore.PUSH}:
            raise PolicyDenied(
                "sensitive_storage_denied",
                "Application details stay out of logs, notifications, and plain device cache.",
            )
        return


def assert_secret_handling(kind: SecretKind, store: DeviceStore) -> None:
    if kind == SecretKind.ACCESS_TOKEN and store == DeviceStore.SECURE_STORAGE:
        return
    raise PolicyDenied(
        "secret_handling_denied",
        "Passwords, OTPs, and session cookies are not stored. Access tokens use secure storage.",
    )


def assert_processor_approved(
    *,
    processor_id: str,
    data_class: DataClass,
    approved: Mapping[str, AbstractSet[DataClass]],
) -> None:
    allowed = approved.get(processor_id)
    if not processor_id or not allowed or data_class not in allowed:
        raise PolicyDenied(
            "processor_not_approved",
            "This processor is not approved for this data.",
        )


def assert_deletion_plan(stores: AbstractSet[str]) -> None:
    missing = tuple(sorted(REQUIRED_DELETION_STORES - stores))
    if missing:
        raise PolicyDenied(
            "deletion_plan_incomplete",
            "Deletion plan is missing required stores.",
            missing,
        )


def notification_text(event: str) -> str:
    try:
        return NOTIFICATIONS[event]
    except KeyError as exc:
        raise PolicyDenied(
            "notification_event_unknown",
            "Unknown notification events are not sent.",
        ) from exc


def assert_document_subject(*, applicant_name: str, subject_name: str) -> None:
    applicant = _norm_name(applicant_name)
    subject = _norm_name(subject_name)
    if not applicant or not subject or applicant != subject:
        raise PolicyDenied(
            "document_subject_mismatch",
            "The document subject does not match the applicant.",
        )


def _norm_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return " ".join(normalized.split())
