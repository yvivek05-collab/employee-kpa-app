"""Project-Manager KPAs, project KPA targets and upload reconciliation (2026-11-21).

* A project-wise KPA ticked "Assign to Project Manager" keeps its name, definition, unit and role
  classification, but its employee is the Project Manager of each project in Project Monitoring
  (``projects.manager_id``) instead of the holders of a project-specific role.
* ``project_kpa_links`` is the linkage Project → Project Manager → KPA line (→ target → actuals).
  A change of Project Manager never rewrites a link: the old link is ended (its KPA line, targets and
  actuals stay with the old manager) and a new one starts for the new manager.
* ``project_kpa_targets`` are the targets of those KPAs per financial year + project + KPA
  (one source of truth, applied to whoever is the Project Manager).
* ``upload_batches`` keeps every Excel/CSV upload with its row-by-row reconciliation and decisions."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint, Boolean
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Identity, Tracked, utcnow

LINK_STATUSES = ("Active", "Ended")
PROJECT_TARGET_STATUSES = ("Draft", "Approved", "Inactive")


class KpaPmProject(Tracked, Base):
    """Projects a Project-Manager KPA applies to when its scope is "Selected projects"."""
    __tablename__ = "kpa_pm_projects"
    __table_args__ = (UniqueConstraint("kpa_id", "project_id", name="uq_kpa_pm_project"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProjectKpaLink(Tracked, Base):
    """Project → Project Manager → KPA line. At most one Active link per project + KPA."""
    __tablename__ = "project_kpa_links"
    __table_args__ = (
        CheckConstraint("status in ('Active','Ended')", name="ck_pkl_status"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_pkl_dates"),
        Index("ix_pkl_project_kpa", "organization_id", "project_id", "kpa_id", "status"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("employee_business_roles.id"))
    plan_id: Mapped[str] = mapped_column(ForeignKey("employee_kpa_plans.id"), index=True)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="Active")
    reason: Mapped[str] = mapped_column(Text, default="")
    ended_reason: Mapped[str | None] = mapped_column(Text)
    ended_by: Mapped[str | None] = mapped_column(String(36))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectKpaTarget(Tracked, Base):
    """Target of a Project-Manager KPA for one financial year and project. Approved values are
    applied to the Project Manager's KPA line (weightage, annual target, locked monthly targets)."""
    __tablename__ = "project_kpa_targets"
    __table_args__ = (
        UniqueConstraint("cycle_id", "project_id", "kpa_id", name="uq_project_kpa_target"),
        CheckConstraint("status in ('Draft','Approved','Inactive')", name="ck_pkt_status"),
        CheckConstraint("frequency in ('Monthly','Quarterly','Half-Yearly','Annual')", name="ck_pkt_frequency"),
        CheckConstraint("weightage >= 0 AND weightage <= 100", name="ck_pkt_weightage"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_pkt_dates"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    cycle_id: Mapped[str] = mapped_column(ForeignKey("appraisal_cycles.id"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    target_type: Mapped[str] = mapped_column(String(20), default="Number")
    target_value: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(60), default="")
    frequency: Mapped[str] = mapped_column(String(20), default="Monthly")
    weightage: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    measurement_method: Mapped[str] = mapped_column(Text, default="")
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="Draft")
    remarks: Mapped[str] = mapped_column(Text, default="")
    revision_no: Mapped[int] = mapped_column(Integer, default=0)  # approved revisions so far
    approved_values: Mapped[dict | None] = mapped_column(JSON)  # the values in force (last approval)
    approved_by: Mapped[str | None] = mapped_column(String(36))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class ProjectKpaTargetHistory(Identity, Base):
    """Append-only change history of project KPA targets."""
    __tablename__ = "project_kpa_target_history"
    target_id: Mapped[str] = mapped_column(ForeignKey("project_kpa_targets.id"), index=True)
    action: Mapped[str] = mapped_column(String(30))
    old: Mapped[dict | None] = mapped_column(JSON)
    new: Mapped[dict | None] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[str | None] = mapped_column(String(36))
    actor_name: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class UploadBatch(Identity, Base):
    """One Excel/CSV upload: who, when, the file, the reconciliation of every row and the decisions.
    Kept for good (never deleted)."""
    __tablename__ = "upload_batches"
    __table_args__ = (Index("ix_upload_batches_org_time", "organization_id", "created_at"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    module: Mapped[str] = mapped_column(String(40))  # kpa_library / target_sheet
    context: Mapped[dict | None] = mapped_column(JSON)  # e.g. {"cycle_id": ..., "financial_year": ...}
    file_name: Mapped[str] = mapped_column(String(240))
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="Previewed")  # Previewed / Applied / Cancelled
    counts: Mapped[dict] = mapped_column(JSON, default=dict)
    columns: Mapped[list] = mapped_column(JSON, default=list)
    rows: Mapped[list] = mapped_column(JSON, default=list)
    decisions: Mapped[list | None] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    created_by: Mapped[str | None] = mapped_column(String(36))
    created_by_name: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    applied_by: Mapped[str | None] = mapped_column(String(36))
    applied_by_name: Mapped[str | None] = mapped_column(String(160))
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
