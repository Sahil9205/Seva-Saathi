"""A browser profile id. Cookies and page storage are not columns on this row."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid, event, inspect
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.security.errors import PolicyDenied

_LOCKED = ("user_id", "journey_id", "origin", "created_at")


class BrowserSession(Base):
    __tablename__ = "browser_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), index=True
    )
    journey_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("journeys.id"), index=True
    )
    origin: Mapped[str] = mapped_column(String(300), nullable=False)
    closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


@event.listens_for(BrowserSession, "before_update")
def _guard_browser_session(_mapper, _connection, target: BrowserSession) -> None:
    state = inspect(target)
    for name in _LOCKED:
        if state.attrs[name].history.has_changes():
            raise PolicyDenied("browser_session_invalid", "That browser session cannot be edited.")
    closed = state.attrs.closed.history
    if closed.deleted and closed.deleted[0] is True:
        raise PolicyDenied("browser_session_invalid", "That browser session is closed.")
