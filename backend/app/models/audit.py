"""Append-only audit rows. Updates and deletes are refused in the model and the database."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, String, Uuid, event
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.security.errors import PolicyDenied


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), index=True)
    journey_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), index=True)
    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    details: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )


@event.listens_for(AuditEvent, "before_update")
def _block_audit_update(_mapper, _connection, _target) -> None:  # type: ignore[no-untyped-def]
    raise PolicyDenied("audit_immutable", "Audit events cannot be changed.")


@event.listens_for(AuditEvent, "before_delete")
def _block_audit_delete(_mapper, _connection, _target) -> None:  # type: ignore[no-untyped-def]
    raise PolicyDenied("audit_immutable", "Audit events cannot be changed.")
