"""A journey. The client never writes its state, fee, or submission reference."""

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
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

_TRANSITIONS = {
    "draft": frozenset({"submit_requested"}),
    "submit_requested": frozenset({"execution_in_progress"}),
    "execution_in_progress": frozenset({"submission_unknown", "submitted"}),
    "submission_unknown": frozenset({"submitted"}),
    "submitted": frozenset({"approved", "rejected"}),
}


class Journey(Base):
    __tablename__ = "journeys"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    service_version: Mapped[str | None] = mapped_column(String(120))
    destination_origin: Mapped[str | None] = mapped_column(String(300))
    connector_id: Mapped[str | None] = mapped_column(String(120))
    fee_inr: Mapped[int | None] = mapped_column(Integer)
    application_payload_hash: Mapped[str | None] = mapped_column(String(64))
    submitted_payload_hash: Mapped[str | None] = mapped_column(String(64))
    idempotency_key: Mapped[str | None] = mapped_column(String(64))
    submission_reference: Mapped[str | None] = mapped_column(String(120))
    document_ids: Mapped[list[str] | None] = mapped_column(JSON)
    applicant_name: Mapped[str | None] = mapped_column(String(120))
    consent_text_version: Mapped[str | None] = mapped_column(String(80))
    browser_accepted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


@event.listens_for(Journey, "before_update")
def _guard_journey_state(_mapper, _connection, target: Journey) -> None:
    history = inspect(target).attrs.state.history
    if not history.has_changes():
        return
    old = history.deleted[0] if history.deleted else "draft"
    if target.state not in _TRANSITIONS.get(old, frozenset()):
        raise PolicyDenied("journey_state_invalid", "That journey transition is not allowed.")
