"""Import every model so metadata and guards are registered together."""

from app.models.audit import AuditEvent
from app.models.consent import ConsentRecord
from app.models.document import Document
from app.models.journey import Journey
from app.models.service_version import ServiceVersion
from app.models.session_token import SessionToken
from app.models.user import User

__all__ = [
    "AuditEvent",
    "ConsentRecord",
    "Document",
    "Journey",
    "ServiceVersion",
    "SessionToken",
    "User",
]
