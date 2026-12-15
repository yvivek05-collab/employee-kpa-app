from datetime import datetime
from sqlalchemy import ForeignKey, DateTime, JSON
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class PortalInauguration(Base):
    """The user an administrator chose to inaugurate the portal. On that user's next
    sign-in the portal plays the inauguration (flowers and a spoken message) once,
    and records when it happened."""

    __tablename__ = "portal_inaugurations"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    selected_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    selected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    inaugurated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    voice_settings: Mapped[dict | None] = mapped_column(JSON, nullable=True)
