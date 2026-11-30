"""A signed background job. The signature is checked again when it runs."""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Uuid, event, inspect
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.security.errors import PolicyDenied

_TRANSITIONS = {
    "queued": frozenset({"running"}),
    "running": frozenset({"finished"}),
}


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), index=True
    )
    journey_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("journeys.id"), index=True
    )
    operation: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    signature: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    outcome: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@event.listens_for(Job, "before_update")
def _guard_job_status(_mapper, _connection, target: Job) -> None:
    history = inspect(target).attrs.status.history
    if not history.has_changes():
        return
    old = history.deleted[0] if history.deleted else "queued"
    if target.status not in _TRANSITIONS.get(old, frozenset()):
        raise PolicyDenied("job_state_invalid", "That job transition is not allowed.")
