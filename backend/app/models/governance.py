"""Organisation governance records added 2026-11-17.

* ReportingChangeLog  – every reporting-officer change (chart drag-and-drop, Employee Edit,
  Save Structure): previous / new officer, changed by, date-time, effective date, reason.
* AuthorityChange     – role and authority changes (role granted / removed, alternate
  Structure Approver assigned / removed): old value, new value, changed by, date-time.
* StructureApprover   – alternate Structure Approvers assigned by a Company Admin / Super Admin.
  Department Heads approve structure versions by default.
* AnnualTarget (+ history, documents) – one annual target per employee, financial year and
  KPA line, with Draft → Submitted → Approved / Returned for Correction.

The two log tables and the target history are append-only (deploy/ubuntu/grants.sql).
"""
from datetime import date, datetime
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint, CheckConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Identity, Tracked, utcnow


class ReportingChangeLog(Identity, Base):
    __tablename__ = "reporting_change_logs"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    structure_id: Mapped[str | None] = mapped_column(ForeignKey("organization_structure_versions.id"))
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    old_manager_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    new_manager_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    old_secondary_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    new_secondary_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    area_of_responsibility: Mapped[str | None] = mapped_column(Text)
    effective_date: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(30))  # chart_drag / employee_edit / structure_save
    changed_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class AuthorityChange(Identity, Base):
    __tablename__ = "authority_changes"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    subject_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    subject_employee_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    kind: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class StructureApprover(Tracked, Base):
    __tablename__ = "structure_approvers"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    reason: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[str | None] = mapped_column(String(36))


class StructureEditor(Tracked, Base):
    """Employees nominated by Admin to create and edit the Organisation Structure (2026-11-19)."""
    __tablename__ = "structure_editors"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    reason: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[str | None] = mapped_column(String(36))


class KpaFyTarget(Tracked, Base):
    """Financial-year KPA target sheet: monthly targets Apr–Mar and the annual target of one KPA."""
    __tablename__ = "kpa_fy_targets"
    __table_args__ = (UniqueConstraint("cycle_id", "kpa_id", name="uq_kpa_fy_target_cycle_kpa"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    cycle_id: Mapped[str] = mapped_column(ForeignKey("appraisal_cycles.id"))
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    months: Mapped[list] = mapped_column(JSON, default=list)  # 12 values (Apr..Mar), None = not set
    annual: Mapped[float | None] = mapped_column(Numeric(20, 4))
    remarks: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class KpaFyTargetHistory(Identity, Base):
    __tablename__ = "kpa_fy_target_history"
    target_id: Mapped[str] = mapped_column(ForeignKey("kpa_fy_targets.id"), index=True)
    source: Mapped[str] = mapped_column(String(20))  # screen / upload
    old: Mapped[dict | None] = mapped_column(JSON)
    new: Mapped[dict | None] = mapped_column(JSON)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


TARGET_STATUSES = ("Draft", "Submitted", "Approved", "Returned")


class AnnualTarget(Tracked, Base):
    __tablename__ = "annual_kpa_targets"
    __table_args__ = (
        # No duplicate target for the same employee, financial year and KPA line.
        UniqueConstraint("employee_id", "cycle_id", "plan_id", name="uq_annual_target_employee_cycle_plan"),
        CheckConstraint("status in ('Draft','Submitted','Approved','Returned')", name="ck_annual_target_status"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    cycle_id: Mapped[str] = mapped_column(ForeignKey("appraisal_cycles.id"), index=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("employee_kpa_plans.id"))
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    target: Mapped[str | None] = mapped_column(Text)
    remarks: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="Draft")
    return_reason: Mapped[str | None] = mapped_column(Text)
    submitted_by: Mapped[str | None] = mapped_column(String(36))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(String(36))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class AnnualTargetHistory(Identity, Base):
    __tablename__ = "annual_kpa_target_history"
    target_id: Mapped[str] = mapped_column(ForeignKey("annual_kpa_targets.id"), index=True)
    action: Mapped[str] = mapped_column(String(30))
    old: Mapped[dict | None] = mapped_column(JSON)
    new: Mapped[dict | None] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AnnualTargetDocument(Tracked, Base):
    __tablename__ = "annual_kpa_target_documents"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    target_id: Mapped[str] = mapped_column(ForeignKey("annual_kpa_targets.id"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    file_name: Mapped[str] = mapped_column(String(240))
    media_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_path: Mapped[str | None] = mapped_column(String(300))
    stored_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    scan_status: Mapped[str] = mapped_column(String(20), default="not_scanned")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[str | None] = mapped_column(String(36))

    content = b""  # evidence_files.response() reads files from storage_path only
