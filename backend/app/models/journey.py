"""A draft journey. Official context is filled by server code, not by the client."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Journey(Base):
    __tablename__ = "journeys"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    service_version: Mapped[str | None] = mapped_column(String(120))
    destination_origin: Mapped[str | None] = mapped_column(String(300))
    connector_id: Mapped[str | None] = mapped_column(String(120))
    fee_inr: Mapped[int | None] = mapped_column(Integer)
    application_payload_hash: Mapped[str | None] = mapped_column(String(64))
    document_ids: Mapped[list[str] | None] = mapped_column(JSON)
    consent_text_version: Mapped[str | None] = mapped_column(String(80))
