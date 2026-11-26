from datetime import date, datetime
from sqlalchemy import (
    BigInteger,
    DateTime,
    String,
    ForeignKey,
    Boolean,
    Date,
    Text,
    Integer,
    JSON,
    LargeBinary,
    UniqueConstraint,
    CheckConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, deferred
from app.db.base import Base, Tracked
from app.models.projects import ScopedMaster


class BusinessRole(ScopedMaster, Base):
    __tablename__ = "business_roles"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    description: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class MeasurementUnit(ScopedMaster, Base):
    __tablename__ = "measurement_units"
    __table_args__ = (
        UniqueConstraint("organization_id", "code"),
        CheckConstraint("value_type in ('Number','Text','Date','Yes/No')"),
    )
    value_type: Mapped[str] = mapped_column(String(20), default="Number")
    aggregation: Mapped[str] = mapped_column(String(20), default="Sum")
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class KpaDefinition(ScopedMaster, Base):
    darpan_dept_code: Mapped[str | None] = mapped_column(String(40))
    darpan_dept_name: Mapped[str | None] = mapped_column(String(160))
    __tablename__ = "kpa_definitions"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    description: Mapped[str | None] = mapped_column(Text)
    unit_id: Mapped[str] = mapped_column(ForeignKey("measurement_units.id"))
    evidence_required: Mapped[bool] = mapped_column(Boolean, default=True)
    # Accepted evidence formats for this KPA (NULL = the company's KPA-evidence rule).
    evidence_extensions: Mapped[list | None] = mapped_column(JSON)
    # Project-wise KPAs become one employee KPA per assigned project, named "<name> (<project>)".
    project_wise: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # 2026-11-21: a project-wise KPA can be given to each project's Project Manager (Project
    # Monitoring) instead of the holders of its role. Scope: "ongoing" projects or "selected" ones.
    assign_to_pm: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    pm_scope: Mapped[str] = mapped_column(String(10), default="ongoing", server_default="ongoing")
    category: Mapped[str] = mapped_column(String(40), default="Other")
    financial_year: Mapped[str | None] = mapped_column(String(20))
    reporting_frequency: Mapped[str] = mapped_column(String(20), default="Monthly")
    aggregation_method: Mapped[str | None] = mapped_column(String(20))
    validation_rules: Mapped[dict | None] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class RoleKpaMapping(Tracked, Base):
    __tablename__ = "role_kpa_mappings"
    __table_args__ = (UniqueConstraint("role_id", "kpa_id"),)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    role_id: Mapped[str] = mapped_column(ForeignKey("business_roles.id"))
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class EmployeeBusinessRole(Tracked, Base):
    __tablename__ = "employee_business_roles"
    __table_args__ = (
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from"),
    )
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    role_id: Mapped[str] = mapped_column(ForeignKey("business_roles.id"))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    # NULL = role assignment; "pm" = created for a project's Project Manager (services/project_kpa.py)
    source: Mapped[str | None] = mapped_column(String(20))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class EmployeeKpaPlan(Tracked, Base):
    __tablename__ = "employee_kpa_plans"
    __table_args__ = (UniqueConstraint("assignment_id", "kpa_id"),)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    assignment_id: Mapped[str] = mapped_column(
        ForeignKey("employee_business_roles.id"), index=True
    )
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    # Definition snapshots prevent directory edits from rewriting employee history.
    kpa_code: Mapped[str] = mapped_column(String(40))
    kpa_name: Mapped[str] = mapped_column(String(160))
    kpa_description: Mapped[str | None] = mapped_column(Text)
    unit_name: Mapped[str] = mapped_column(String(160))
    value_type: Mapped[str] = mapped_column(String(20))
    aggregation: Mapped[str] = mapped_column(String(20))
    evidence_required: Mapped[bool] = mapped_column(Boolean)
    validation_rules: Mapped[dict | None] = mapped_column(JSON)
    weightage: Mapped[str | None] = mapped_column(String(30))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)


class MonthlyPerformance(Tracked, Base):
    __tablename__ = "monthly_performance"
    __table_args__ = (UniqueConstraint("plan_id", "period_id"),)
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    plan_id: Mapped[str] = mapped_column(
        ForeignKey("employee_kpa_plans.id"), index=True
    )
    period_id: Mapped[str] = mapped_column(
        ForeignKey("appraisal_periods.id"), index=True
    )
    target: Mapped[str | None] = mapped_column(Text)
    actual: Mapped[str | None] = mapped_column(Text)
    remarks: Mapped[str | None] = mapped_column(Text)
    workflow_status: Mapped[str] = mapped_column(String(20), default="Not Started", index=True)
    target_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    variance_reason: Mapped[str | None] = mapped_column(Text)
    calculation_details: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class PerformanceEvidence(Tracked, Base):
    __tablename__ = "performance_evidence"
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    monthly_id: Mapped[str] = mapped_column(
        ForeignKey("monthly_performance.id"), index=True
    )
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    evidence_date: Mapped[date] = mapped_column(Date)
    file_name: Mapped[str] = mapped_column(String(240))
    media_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    document_version: Mapped[int] = mapped_column(Integer, default=1)
    previous_id: Mapped[str | None] = mapped_column(ForeignKey("performance_evidence.id"))
    review_status: Mapped[str] = mapped_column(String(20), default="Pending")
    review_remarks: Mapped[str | None] = mapped_column(Text)
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary))
    # Files uploaded from Phase 4 on live in the evidence folder (storage_path, relative);
    # older files stay in `content` until moved. stored_bytes = space used now (0 once erased).
    storage_path: Mapped[str | None] = mapped_column(String(300))
    stored_bytes: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    module: Mapped[str] = mapped_column(String(30), default="kpa", server_default="kpa")
    scan_status: Mapped[str] = mapped_column(String(20), default="not_scanned", server_default="not_scanned")
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[str | None] = mapped_column(String(36))


class PerformanceHistory(Tracked, Base):
    __tablename__ = "performance_history"
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    plan_id: Mapped[str] = mapped_column(
        ForeignKey("employee_kpa_plans.id"), index=True
    )
    action: Mapped[str] = mapped_column(String(60))
    reason: Mapped[str] = mapped_column(Text)
    snapshot: Mapped[dict] = mapped_column(JSON)
