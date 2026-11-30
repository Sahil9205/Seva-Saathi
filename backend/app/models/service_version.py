"""One reviewed definition of a government service.

A version is inserted once. The only later change is marking it verified.
A verified row cannot be edited. A fee change is a new version.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    event,
    inspect,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.security.errors import PolicyDenied

_LOCKED = (
    "service_id",
    "version",
    "display_name",
    "jurisdiction",
    "source_ref",
    "fee_inr",
    "max_age_days",
    "connector_id",
    "connector_kind",
    "destination_origin",
    "official_api_supported",
    "browser_permitted",
    "handoff_pinned",
    "created_at",
)


class ServiceVersion(Base):
    __tablename__ = "service_versions"
    __table_args__ = (
        UniqueConstraint(
            "service_id",
            "version",
            name="uq_service_versions_service_id_version",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    service_id: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(160), nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(80), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    fee_inr: Mapped[int] = mapped_column(Integer, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")
    verified_on: Mapped[date | None] = mapped_column(Date)
    max_age_days: Mapped[int] = mapped_column(Integer, nullable=False)
    connector_id: Mapped[str] = mapped_column(String(80), nullable=False)
    connector_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    destination_origin: Mapped[str] = mapped_column(String(300), nullable=False)
    official_api_supported: Mapped[bool] = mapped_column(Boolean, nullable=False)
    browser_permitted: Mapped[bool] = mapped_column(Boolean, nullable=False)
    handoff_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@event.listens_for(ServiceVersion, "before_update")
def _freeze_service_version(_mapper, _connection, target: ServiceVersion) -> None:
    state = inspect(target)
    status = state.attrs.verification_status.history
    if status.deleted and status.deleted[0] == "verified":
        raise PolicyDenied("service_immutable", "A verified service version cannot be edited.")
    for name in _LOCKED:
        if state.attrs[name].history.has_changes():
            raise PolicyDenied("service_immutable", "A verified service version cannot be edited.")
    becoming_verified = (
        status.deleted
        and status.deleted[0] == "draft"
        and target.verification_status == "verified"
    )
    if state.attrs.verified_on.history.has_changes() and not becoming_verified:
        raise PolicyDenied("service_immutable", "A verified service version cannot be edited.")
    if status.has_changes() and not becoming_verified:
        raise PolicyDenied("service_immutable", "A verified service version cannot be edited.")
