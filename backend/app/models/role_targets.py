"""Role-Based Target Management: the central Role–KPA–Target Master.

Targets are set once per Financial Year + Department (or all departments) + Role + KPA and are
inherited by every employee holding that role. Employees never get separate manual allocation;
an employee-specific change is an approved exception that leaves the master untouched.
Nothing here is ever deleted: lines are deactivated, every approved state is kept as a version,
and every action is written to role_target_audit (append-only)."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Identity, Tracked, utcnow

LINE_STATUSES = ("Draft", "Submitted", "Approved", "Active", "Inactive")
FREQUENCIES = ("Monthly", "Quarterly", "Half-Yearly", "Annual")
TARGET_TYPES = ("Number", "Percentage", "Amount", "Text", "Milestone", "Formula")
EVIDENCE = ("Mandatory", "Optional", "Not Required")
ALL_DEPARTMENTS = "ALL"


class RoleKpaTarget(Tracked, Base):
    """One master line. department_key is the department id, or "ALL" for every department."""
    __tablename__ = "role_kpa_targets"
    __table_args__ = (
        UniqueConstraint("organization_id", "cycle_id", "department_key", "role_id", "kpa_id", name="uq_role_kpa_target"),
        CheckConstraint("status in ('Draft','Submitted','Approved','Active','Inactive')", name="ck_rkt_status"),
        CheckConstraint("frequency in ('Monthly','Quarterly','Half-Yearly','Annual')", name="ck_rkt_frequency"),
        CheckConstraint("target_type in ('Number','Percentage','Amount','Text','Milestone','Formula')", name="ck_rkt_type"),
        CheckConstraint("weightage >= 0 AND weightage <= 100", name="ck_rkt_weightage"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_rkt_dates"),
        Index("ix_rkt_role_cycle", "organization_id", "cycle_id", "role_id"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    cycle_id: Mapped[str] = mapped_column(ForeignKey("appraisal_cycles.id"))
    department_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    department_key: Mapped[str] = mapped_column(String(36), default=ALL_DEPARTMENTS)
    role_id: Mapped[str] = mapped_column(ForeignKey("business_roles.id"))
    kpa_id: Mapped[str] = mapped_column(ForeignKey("kpa_definitions.id"))
    kpa_code: Mapped[str] = mapped_column(String(40))
    kpa_name: Mapped[str] = mapped_column(String(160))
    kpa_category: Mapped[str] = mapped_column(String(40), default="Other")
    target_description: Mapped[str] = mapped_column(Text, default="")
    frequency: Mapped[str] = mapped_column(String(20), default="Monthly")
    target_type: Mapped[str] = mapped_column(String(20), default="Number")
    target_value: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str] = mapped_column(String(60), default="")
    weightage: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    measurement_method: Mapped[str] = mapped_column(Text, default="")
    evidence_requirement: Mapped[str] = mapped_column(String(20), default="Optional")
    evidence_note: Mapped[str] = mapped_column(Text, default="")
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="Draft")
    approval_remarks: Mapped[str | None] = mapped_column(Text)
    duplicate_override: Mapped[str | None] = mapped_column(Text)  # reason given to save despite a duplicate warning
    weightage_override: Mapped[str | None] = mapped_column(Text)  # reason given to activate with a total other than 100%
    revision_no: Mapped[int] = mapped_column(Integer, default=1)  # approved version in force
    submitted_by: Mapped[str | None] = mapped_column(String(36))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(String(36))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class RoleKpaTargetVersion(Identity, Base):
    """Each approved state of a master line (append-only)."""
    __tablename__ = "role_kpa_target_versions"
    __table_args__ = (UniqueConstraint("line_id", "revision_no", name="uq_rkt_version"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    line_id: Mapped[str] = mapped_column(ForeignKey("role_kpa_targets.id"), index=True)
    revision_no: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    apply_mode: Mapped[str] = mapped_column(String(10), default="new")  # new = only employees assigned later; all = everyone mapped
    effective_from: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[str | None] = mapped_column(String(36))
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RoleTargetRevision(Tracked, Base):
    """A proposed change to an active line; applied only when approved."""
    __tablename__ = "role_target_revisions"
    __table_args__ = (
        CheckConstraint("status in ('Pending','Approved','Rejected','Withdrawn')", name="ck_rtr_status"),
        CheckConstraint("apply_mode in ('new','all')", name="ck_rtr_mode"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    line_id: Mapped[str] = mapped_column(ForeignKey("role_kpa_targets.id"), index=True)
    base_revision_no: Mapped[int] = mapped_column(Integer)
    old_values: Mapped[dict] = mapped_column(JSON)
    new_values: Mapped[dict] = mapped_column(JSON)
    apply_mode: Mapped[str] = mapped_column(String(10))
    effective_from: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="Pending")
    decided_by: Mapped[str | None] = mapped_column(String(36))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_remarks: Mapped[str | None] = mapped_column(Text)
    affected_employees: Mapped[int] = mapped_column(Integer, default=0)


class EmployeeRoleTarget(Tracked, Base):
    """The target an employee's KPA line inherits for one financial year: from the master line
    (source Role), from an approved exception (Exception) or kept from before the master (Legacy)."""
    __tablename__ = "employee_role_targets"
    __table_args__ = (
        UniqueConstraint("plan_id", "cycle_id", name="uq_employee_role_target"),
        CheckConstraint("source in ('Role','Exception','Legacy')", name="ck_ert_source"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    plan_id: Mapped[str] = mapped_column(ForeignKey("employee_kpa_plans.id"))
    cycle_id: Mapped[str] = mapped_column(ForeignKey("appraisal_cycles.id"))
    line_id: Mapped[str] = mapped_column(ForeignKey("role_kpa_targets.id"), index=True)
    revision_no: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(10), default="Role")
    exception_id: Mapped[str | None] = mapped_column(String(36))
    target_value: Mapped[str] = mapped_column(String(200))
    weightage: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    frequency: Mapped[str] = mapped_column(String(20))
    target_type: Mapped[str] = mapped_column(String(20))
    unit: Mapped[str] = mapped_column(String(60), default="")
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class EmployeeTargetException(Tracked, Base):
    """Employee-specific target: recommended by the Reporting Manager, approved by HR/Admin."""
    __tablename__ = "employee_target_exceptions"
    __table_args__ = (
        CheckConstraint("status in ('Pending Recommendation','Recommended','Approved','Rejected','Withdrawn')", name="ck_ete_status"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from", name="ck_ete_dates"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    employee_number: Mapped[str] = mapped_column(String(40))
    employee_name: Mapped[str] = mapped_column(String(160))
    cycle_id: Mapped[str] = mapped_column(ForeignKey("appraisal_cycles.id"))
    line_id: Mapped[str] = mapped_column(ForeignKey("role_kpa_targets.id"))
    plan_id: Mapped[str] = mapped_column(ForeignKey("employee_kpa_plans.id"))
    original_target: Mapped[str] = mapped_column(String(200))
    original_weightage: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    revised_target: Mapped[str] = mapped_column(String(200))
    revised_weightage: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="Pending Recommendation")
    recommended_by: Mapped[str | None] = mapped_column(String(36))
    recommended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recommendation_remarks: Mapped[str | None] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(String(36))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_remarks: Mapped[str | None] = mapped_column(Text)
    approval_ref: Mapped[str | None] = mapped_column(String(40))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class RoleTargetUpload(Identity, Base):
    """One Excel bulk upload with its row-wise results (kept for the error report)."""
    __tablename__ = "role_target_uploads"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    file_name: Mapped[str] = mapped_column(String(240))
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    success_rows: Mapped[int] = mapped_column(Integer, default=0)
    error_rows: Mapped[int] = mapped_column(Integer, default=0)
    results: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RoleTargetAudit(Identity, Base):
    """Non-editable audit trail of the module (UPDATE / DELETE revoked on the server)."""
    __tablename__ = "role_target_audit"
    __table_args__ = (Index("ix_rta_org_time", "organization_id", "at"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[str | None] = mapped_column(String(36))
    user_name: Mapped[str] = mapped_column(String(160))
    user_role: Mapped[str] = mapped_column(String(200), default="")
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(30))  # line / revision / exception / upload / activation / access
    entity_id: Mapped[str | None] = mapped_column(String(36))
    line_id: Mapped[str | None] = mapped_column(String(36), index=True)
    employee_id: Mapped[str | None] = mapped_column(String(36), index=True)
    old_value: Mapped[dict | None] = mapped_column(JSON)
    new_value: Mapped[dict | None] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(Text)
    approval_ref: Mapped[str | None] = mapped_column(String(40))
