"""Safety and Project PPM (Project Portfolio Management) modules.

Both modules keep project-wise registers of several kinds (Safety: incidents, observations,
permits to work, man-hours, training; PPM: status reports, milestones, risks, issues, budget
lines, resources). The fields of each kind are defined in app/services/registers.py; the
common columns are real columns and the kind-specific values sit in ``data``.

Records are never deleted: they are archived and restored, and every change is written to
the module's append-only history table."""
from datetime import date, datetime
from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Identity, utcnow


class _RegisterRecord(Identity):
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    seq: Mapped[int] = mapped_column(Integer)
    ref_no: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    event_date: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(String(30))  # workflow state of the kind
    owner_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    due_date: Mapped[date | None] = mapped_column(Date)
    closed_on: Mapped[date | None] = mapped_column(Date)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(10), default="Active")  # Active / Archived
    archive_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer, default=1)


class _RegisterHistory(Identity):
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    by_id: Mapped[str | None] = mapped_column(String(36))
    by_name: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(40))  # Created / Updated / <state change> / Archived / Restored
    changes: Mapped[dict] = mapped_column(JSON, default=dict)  # field -> [old, new]
    remark: Mapped[str] = mapped_column(Text, default="")


class SafetyRecord(_RegisterRecord, Base):
    __tablename__ = "safety_records"
    __table_args__ = (UniqueConstraint("organization_id", "kind", "seq", name="uq_safety_records_seq"),
                      Index("ix_safety_records_kind", "organization_id", "kind"))


class SafetyHistory(_RegisterHistory, Base):
    __tablename__ = "safety_record_history"
    record_id: Mapped[str] = mapped_column(ForeignKey("safety_records.id"), index=True)


class PpmRecord(_RegisterRecord, Base):
    __tablename__ = "ppm_records"
    __table_args__ = (UniqueConstraint("organization_id", "kind", "seq", name="uq_ppm_records_seq"),
                      Index("ix_ppm_records_kind", "organization_id", "kind"))


class PpmHistory(_RegisterHistory, Base):
    __tablename__ = "ppm_record_history"
    record_id: Mapped[str] = mapped_column(ForeignKey("ppm_records.id"), index=True)
