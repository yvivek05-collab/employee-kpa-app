from datetime import date
from sqlalchemy import (
    String,
    Text,
    ForeignKey,
    JSON,
    Boolean,
    Integer,
    Date,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Tracked


class ProjectKpaMapping(Tracked, Base):
    __tablename__ = "project_kpa_mappings"
    __table_args__ = (UniqueConstraint("project_id", "kpa_id", "role_id"),)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    role_id: Mapped[str] = mapped_column(ForeignKey("business_roles.id"))
    project_role_id: Mapped[str] = mapped_column(ForeignKey("project_roles.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class WorkflowEvent(Tracked, Base):
    __tablename__ = "kpa_workflow_events"
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    monthly_id: Mapped[str] = mapped_column(
        ForeignKey("monthly_performance.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    from_status: Mapped[str] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    remarks: Mapped[str] = mapped_column(Text)
    snapshot: Mapped[dict] = mapped_column(JSON)


class KpaWorkbookImport(Tracked, Base):
    __tablename__ = "kpa_workbook_imports"
    __table_args__ = (UniqueConstraint("organization_id", "sha256"),)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    filename: Mapped[str] = mapped_column(String(240))
    sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="Preview")
    payload: Mapped[dict] = mapped_column(JSON)


class ProjectActual(Tracked, Base):
    __tablename__ = "kpa_project_actuals"
    __table_args__ = (UniqueConstraint("project_id", "kpa_id", "period_id"),)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    period_id: Mapped[str] = mapped_column(
        ForeignKey("appraisal_periods.id"), index=True
    )
    value: Mapped[str] = mapped_column(Text)
    target: Mapped[str | None] = mapped_column(Text)
    remarks: Mapped[str] = mapped_column(Text)
    source_monthly_id: Mapped[str] = mapped_column(ForeignKey("monthly_performance.id"))
    status: Mapped[str] = mapped_column(String(20), default="Draft")
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class FormalReview(Tracked, Base):
    __tablename__ = "kpa_formal_reviews"
    __table_args__ = (UniqueConstraint("employee_id", "cycle_id", "review_type"),)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    cycle_id: Mapped[str] = mapped_column(ForeignKey("appraisal_cycles.id"))
    review_type: Mapped[str] = mapped_column(String(20))
    self_assessment: Mapped[str] = mapped_column(Text, default="")
    officer_comments: Mapped[str] = mapped_column(Text, default="")
    rating: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), default="Draft")
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class EvidencePolicy(Tracked, Base):
    __tablename__ = "kpa_evidence_policies"
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), unique=True
    )
    max_mb: Mapped[int] = mapped_column(Integer, default=10)
    extensions: Mapped[list] = mapped_column(
        JSON, default=lambda: ["pdf", "xlsx", "docx", "jpg", "jpeg", "png"]
    )
    rating_scale: Mapped[list | None] = mapped_column(JSON)
    # Company Admin evidence rules (services/evidence_rules.py): per-module formats,
    # count and mandatory status, size per file type, video length, retention.
    rules: Mapped[dict | None] = mapped_column(JSON)


class TargetRevision(Tracked, Base):
    __tablename__ = "kpa_target_revisions"
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    monthly_id: Mapped[str] = mapped_column(
        ForeignKey("monthly_performance.id"), index=True
    )
    old_value: Mapped[str] = mapped_column(Text)
    proposed_value: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    monthly_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="Pending")
    review_remarks: Mapped[str | None] = mapped_column(Text)
