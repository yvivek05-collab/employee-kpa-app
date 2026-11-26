from datetime import datetime
from sqlalchemy import ForeignKey, DateTime, String, LargeBinary, Boolean, JSON, Text, false
from sqlalchemy.orm import Mapped, mapped_column, deferred
from app.db.base import Base, Identity, utcnow


class PortalBranding(Base):
    """A company's branding: sign-in page, sidebar, browser tab and colours.
    Empty fields fall back to the defaults. Changed by the Super Admin, or by the
    Company Admin when allowed (and approved first when approval mode is on)."""

    __tablename__ = "portal_branding"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    organization_name: Mapped[str | None] = mapped_column(String(120))
    short_name: Mapped[str | None] = mapped_column(String(60))
    application_name: Mapped[str | None] = mapped_column(String(120))
    logo: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    logo_media_type: Mapped[str | None] = mapped_column(String(40))
    favicon: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    favicon_media_type: Mapped[str | None] = mapped_column(String(40))
    login_image: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    login_image_media_type: Mapped[str | None] = mapped_column(String(40))
    primary_color: Mapped[str | None] = mapped_column(String(7))
    accent_color: Mapped[str | None] = mapped_column(String(7))
    welcome_heading: Mapped[str | None] = mapped_column(String(160))
    welcome_message: Mapped[str | None] = mapped_column(String(400))
    support_email: Mapped[str | None] = mapped_column(String(254))
    helpdesk: Mapped[str | None] = mapped_column(String(200))
    privacy_url: Mapped[str | None] = mapped_column(String(500))
    terms_url: Mapped[str | None] = mapped_column(String(500))
    # White-label: hiding "Powered by" needs Premium + eligibility set by the Super Admin.
    hide_powered_by: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    powered_by_placement: Mapped[str | None] = mapped_column(String(10))  # left | center | right
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BrandingRequest(Identity, Base):
    """A Company Admin's branding change waiting for the Super Admin (approval mode)."""

    __tablename__ = "branding_requests"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    submitted_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    data: Mapped[dict] = mapped_column(JSON)  # text fields and which images change
    logo: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    favicon: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    login_image: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    status: Mapped[str] = mapped_column(String(20), default="Pending")  # Pending | Approved | Rejected | Withdrawn
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remarks: Mapped[str | None] = mapped_column(Text)
