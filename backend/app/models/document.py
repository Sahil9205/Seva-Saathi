"""A document the server has hashed. The file bytes are not stored."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
    event,
    inspect,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.security.errors import PolicyDenied

_LOCKED = ("user_id", "journey_id", "content_sha256", "byte_size", "media_type", "created_at")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), index=True
    )
    journey_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("journeys.id"), index=True
    )
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    media_type: Mapped[str] = mapped_column(String(32), nullable=False)
    subject_matched: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@event.listens_for(Document, "before_update")
def _freeze_matched_document(_mapper, _connection, target: Document) -> None:
    state = inspect(target)
    matched = state.attrs.subject_matched.history
    if matched.deleted and matched.deleted[0] is True:
        raise PolicyDenied("document_immutable", "A matched document cannot be edited.")
    for name in _LOCKED:
        if state.attrs[name].history.has_changes():
            raise PolicyDenied("document_immutable", "A matched document cannot be edited.")
    if matched.has_changes() and target.subject_matched is not True:
        raise PolicyDenied("document_immutable", "A matched document cannot be edited.")
