"""Project Monitoring (Sutradhar PM / Project Brain rules), stage 1: lifecycle and approvals.

Projects are the company's shared Project List (table ``projects``). ``pm_projects`` holds
the monitoring data of each project (lifecycle stage, approval route, Project ID ...).
A project without a ``pm_projects`` row gets one the first time Project Monitoring lists it.
"""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (
    Boolean, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint, Index, false,
)
from sqlalchemy import select
from sqlalchemy.orm import Mapped, mapped_column, column_property
from app.models.mm import MmAtRecord
from app.services.monitoring_rules import STAGE2
from app.db.base import Base, Identity, utcnow


class PmProject(Base):
    __tablename__ = "pm_projects"
    __table_args__ = (UniqueConstraint("organization_id", "project_no", name="uq_pm_projects_no"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    project_no: Mapped[str] = mapped_column(String(60))  # e.g. RSP/Proj/2026-2027/001
    stage: Mapped[int] = mapped_column(Integer, default=0)
    linked_at_no = column_property(
        select(MmAtRecord.at_no).where(MmAtRecord.project_id == project_id,
            MmAtRecord.status == "Active", MmAtRecord.at_no.is_not(None), MmAtRecord.at_no != "")
        .order_by(MmAtRecord.at_date.desc().nulls_last(), MmAtRecord.created_at.desc(), MmAtRecord.id)
        .limit(1).correlate_except(MmAtRecord).scalar_subquery()
    )

    @property
    def business_no(self) -> str:
        if self.stage > STAGE2:
            return self.po_no or self.linked_at_no or ""
        return self.pr_no or ""

    appendix_month_origin: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    route: Mapped[str] = mapped_column(String(12), default="plant")  # plant / corporate / board
    dropped: Mapped[bool] = mapped_column(Boolean, default=False)
    dept_name: Mapped[str | None] = mapped_column(String(120))  # shown when no department is linked
    expected_finish: Mapped[date | None] = mapped_column(Date)
    delay_reason: Mapped[str] = mapped_column(Text, default="")
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    progress: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    registered_on: Mapped[date | None] = mapped_column(Date)
    completed_on: Mapped[date | None] = mapped_column(Date)
    commissioned_on: Mapped[date | None] = mapped_column(Date)
    # Purchase Requisition / Purchase Order numbers (Project MM). CAPEX shows the PR No. and,
    # after contract signing, the PO No.; project_no stays the internal registration number.
    pr_no: Mapped[str | None] = mapped_column(String(60))
    po_no: Mapped[str | None] = mapped_column(String(60))
    # Admin added / released the project as Ongoing; Stage-II, LOA and contract details follow when available.
    admin_released: Mapped[bool] = mapped_column(Boolean, default=False)
    released_by: Mapped[str | None] = mapped_column(String(160))
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    release_note: Mapped[str | None] = mapped_column(Text)
    # 2026-11-20: a Plant Level AMR project (gross cost below the AMR threshold, 30 Cr) is monitored only
    # when Admin selects it; Corporate AMR projects are monitored once the contract effective date is saved.
    monitor_selected: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    selected_by: Mapped[str | None] = mapped_column(String(160))
    selected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PmPlanningAccess(Identity, Base):
    """Admin gives a person CAPEX + S-Curve planning rights on one project (or every project, project_id NULL).
    Project Managers have these rights on their own projects without a grant. Never deleted (withdrawn)."""
    __tablename__ = "pm_planning_access"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"))
    reason: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    granted_by: Mapped[str | None] = mapped_column(String(36))
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_by: Mapped[str | None] = mapped_column(String(36))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PmProjectDocument(Identity, Base):
    """Supporting documents of the approval & contract data (2026-11-19): the LOA copy (kind "loa") and the
    signed contract / effective-date document (kind "effective"). Files are kept like evidence files."""
    __tablename__ = "pm_project_documents"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    file_name: Mapped[str] = mapped_column(String(240))
    media_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_path: Mapped[str | None] = mapped_column(String(300))
    stored_bytes: Mapped[int] = mapped_column(Integer, default=0)
    scan_status: Mapped[str] = mapped_column(String(20), default="not_scanned")
    uploaded_by: Mapped[str | None] = mapped_column(String(36))
    uploaded_by_name: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[str | None] = mapped_column(String(36))

    content = b""  # evidence_files.response() reads files from storage_path only


class PmExpertOpinion(Identity, Base):
    """Expert Opinion notes on a project's S-Curve planning (append-only)."""
    __tablename__ = "pm_expert_opinions"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    fy: Mapped[str | None] = mapped_column(String(10))
    expert: Mapped[str] = mapped_column(String(160), default="")
    opinion: Mapped[str] = mapped_column(Text)
    by_id: Mapped[str | None] = mapped_column(String(36))
    by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PmWorkflowStep(Identity, Base):
    """Approval process of a pre-execution stage (defaults: the 37 Sutradhar steps)."""
    __tablename__ = "pm_workflow_steps"
    __table_args__ = (UniqueConstraint("organization_id", "key", name="uq_pm_steps_key"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    key: Mapped[str] = mapped_column(String(80))
    stage_key: Mapped[str] = mapped_column(String(20))  # formulation / stage1 / tendering / stage2
    no: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(200))
    plant: Mapped[bool] = mapped_column(Boolean, default=True)
    corporate: Mapped[bool] = mapped_column(Boolean, default=True)
    board: Mapped[bool] = mapped_column(Boolean, default=True)
    data_field: Mapped[str] = mapped_column(String(10), default="Date")  # Date / Amount
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    system: Mapped[bool] = mapped_column(Boolean, default=False)


class PmApprovalValue(Base):
    __tablename__ = "pm_approval_values"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    step_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    on_date: Mapped[date | None] = mapped_column(Date)
    gross: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))  # ₹ crore
    net_itc: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))  # ₹ crore
    # 2026-11-28 (Project MM revised structure): exact amount in ₹ (net of ITC) entered in Project MM,
    # and the target (planned) date of the milestone for delay / timeline. gross keeps the ₹ crore figure.
    amount_rs: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    target_date: Mapped[date | None] = mapped_column(Date)
    remark: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str | None] = mapped_column(String(160))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PmHistory(Identity, Base):
    __tablename__ = "pm_history"
    __table_args__ = (Index("ix_pm_history_project", "project_id"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    on_date: Mapped[date] = mapped_column(Date)
    from_stage: Mapped[str] = mapped_column(String(40), default="")
    to_stage: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(200))
    by_name: Mapped[str] = mapped_column(String(160))
    remark: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PmProgressLog(Identity, Base):
    __tablename__ = "pm_progress_log"
    __table_args__ = (Index("ix_pm_progress_project", "project_id", "on_date"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    on_date: Mapped[date] = mapped_column(Date)
    pct: Mapped[Decimal] = mapped_column(Numeric(6, 2))


class PmSettings(Base):
    corridor_pages: Mapped[list | None] = mapped_column(JSON)
    display_character: Mapped[dict | None] = mapped_column(JSON)
    __tablename__ = "pm_settings"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    amr_threshold: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=30)  # ₹ crore, 0–50
    id_prefix: Mapped[str] = mapped_column(String(20), default="RSP")
    lock_backdated: Mapped[bool] = mapped_column(Boolean, default=True)  # Plant AMR scheme: past months
    appendix_lock_after_publish: Mapped[bool] = mapped_column(Boolean, default=True)
    dpr_backdate_days: Mapped[int] = mapped_column(Integer, default=3)
    lock_be: Mapped[bool] = mapped_column(Boolean, default=False)  # BE entries of Plant Level AMR projects
    lock_re: Mapped[bool] = mapped_column(Boolean, default=False)  # RE entries of Plant Level AMR projects
    plant_contracts_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    plant_dpr_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    plant_scurve_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    tv_activity_seconds: Mapped[int] = mapped_column(Integer, default=5, server_default="5", nullable=False)
    notesheet_retention_days: Mapped[int] = mapped_column(Integer, default=30)  # trash purge
    fy_open: Mapped[list | None] = mapped_column(JSON)  # FYs open for entry; NULL = previous, current, next


# ------------------------------------------------------------------ stage 2: execution
class PmContract(Identity, Base):
    __tablename__ = "pm_contracts"
    __table_args__ = (Index("ix_pm_contracts_project", "project_id"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    contract_no: Mapped[str] = mapped_column(String(60))
    contractor: Mapped[str] = mapped_column(String(200), default="")
    executing_agency: Mapped[str] = mapped_column(String(200), default="")
    award_date: Mapped[date | None] = mapped_column(Date)
    value: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0)  # ₹ crore
    start: Mapped[date | None] = mapped_column(Date)
    finish: Mapped[date | None] = mapped_column(Date)
    remarks: Mapped[str] = mapped_column(Text, default="")


class PmAppendixActivity(Identity, Base):
    """Appendix-2 activity of a project (seeds the S-Curve plan activities)."""
    __tablename__ = "pm_appendix_activities"
    __table_args__ = (Index("ix_pm_appendix_project", "project_id"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    contract_id: Mapped[str | None] = mapped_column(ForeignKey("pm_contracts.id", ondelete="SET NULL"))
    grp: Mapped[str] = mapped_column(String(120), default="")
    name: Mapped[str] = mapped_column(String(160))
    uom: Mapped[str] = mapped_column(String(30), default="")
    scope_qty: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=0)
    weight: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    start: Mapped[date | None] = mapped_column(Date)
    finish: Mapped[date | None] = mapped_column(Date)
    start_month: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    finish_month: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    indent_level: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sort: Mapped[int] = mapped_column(Integer, default=0)


class PmBillingMilestone(Identity, Base):
    __tablename__ = "pm_billing_milestones"
    __table_args__ = (Index("ix_pm_billing_project", "project_id"),)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    contract_id: Mapped[str | None] = mapped_column(ForeignKey("pm_contracts.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(160))
    billing_code: Mapped[str | None] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    uom: Mapped[str | None] = mapped_column(String(40))
    total_budget: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    unit_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    line_value: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    indent_level: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0)  # ₹ crore
    due_date: Mapped[date | None] = mapped_column(Date)
    completion_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="Pending")
    billed_date: Mapped[date | None] = mapped_column(Date)
    paid_date: Mapped[date | None] = mapped_column(Date)
    remarks: Mapped[str] = mapped_column(Text, default="")
    sort: Mapped[int] = mapped_column(Integer, default=0)


class PmCorporateAmr(Base):
    __tablename__ = "pm_corporate_amr"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    executing_agency: Mapped[str] = mapped_column(String(200), default="")
    sanction_letter_no: Mapped[str] = mapped_column(String(120), default="")
    sanction_date: Mapped[date | None] = mapped_column(Date)
    anticipated_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))  # ₹ crore
    remarks: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str | None] = mapped_column(String(160))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PmPlantAmr(Base):
    __tablename__ = "pm_plant_amr"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    scheme_no: Mapped[str] = mapped_column(String(120), default="")
    executing_agency: Mapped[str] = mapped_column(String(200), default="")
    remarks: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str | None] = mapped_column(String(160))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PmPlantAmrMonthly(Base):
    __tablename__ = "pm_plant_amr_monthly"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # YYYY-MM
    physical_progress: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    expected_finish: Mapped[date | None] = mapped_column(Date)
    edc: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    idc: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    remarks: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str | None] = mapped_column(String(160))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# ------------------------------------------------------------------ stage 3: S-Curve planning and DPR
class PmScurvePlan(Identity, Base):
    __tablename__ = "pm_scurve_plans"
    __table_args__ = (UniqueConstraint("project_id", "fy", "version", name="uq_pm_plan_version"),
                      Index("ix_pm_plans_project", "project_id", "fy"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    fy: Mapped[str] = mapped_column(String(7))  # 2026-27
    version: Mapped[int] = mapped_column(Integer, default=0)
    name: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft / published
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    source_plan_id: Mapped[str | None] = mapped_column(String(36))
    created_by: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_by: Mapped[str | None] = mapped_column(String(160))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PmPlanActivity(Identity, Base):
    __tablename__ = "pm_plan_activities"
    __table_args__ = (Index("ix_pm_planact_plan", "plan_id"),)
    plan_id: Mapped[str] = mapped_column(ForeignKey("pm_scurve_plans.id", ondelete="CASCADE"))
    grp: Mapped[str] = mapped_column(String(120), default="")
    name: Mapped[str] = mapped_column(String(160))
    uom: Mapped[str] = mapped_column(String(30), default="")
    scope_qty: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=0)
    weight: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=0)
    actual_till_last_fy: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=0)
    start: Mapped[date | None] = mapped_column(Date)
    finish: Mapped[date | None] = mapped_column(Date)
    expected_finish: Mapped[date | None] = mapped_column(Date)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    appendix_id: Mapped[str | None] = mapped_column(String(36))
    base_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    lineage: Mapped[str | None] = mapped_column(String(36))  # the same activity across revisions
    months: Mapped[list] = mapped_column(JSON, default=list)  # 12 planned quantities, April … March
    future_months: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")


class PmDprEntry(Identity, Base):
    __tablename__ = "pm_dpr_entries"
    __table_args__ = (UniqueConstraint("project_id", "on_date", name="uq_pm_dpr_day"), Index("ix_pm_dpr_date", "on_date"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    plan_id: Mapped[str | None] = mapped_column(ForeignKey("pm_scurve_plans.id", ondelete="SET NULL"))
    on_date: Mapped[date] = mapped_column(Date)
    remarks: Mapped[str] = mapped_column(Text, default="")
    by_name: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PmDprActual(Base):
    __tablename__ = "pm_dpr_actuals"
    __table_args__ = (Index("ix_pm_dpract_activity", "activity_id"),)
    entry_id: Mapped[str] = mapped_column(ForeignKey("pm_dpr_entries.id", ondelete="CASCADE"), primary_key=True)
    activity_id: Mapped[str] = mapped_column(ForeignKey("pm_plan_activities.id", ondelete="CASCADE"), primary_key=True)
    qty: Mapped[Decimal] = mapped_column(Numeric(16, 4), default=0)
    details: Mapped[str] = mapped_column(Text, default="")


class PmDprManpower(Identity, Base):
    __tablename__ = "pm_dpr_manpower"
    entry_id: Mapped[str] = mapped_column(ForeignKey("pm_dpr_entries.id", ondelete="CASCADE"), index=True)
    contractor: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(30), default="Skilled")
    count: Mapped[int] = mapped_column(Integer, default=0)


# ------------------------------------------------------------------ stage 4: CAPEX
class PmCapex(Base):
    """Per project and FY: BE / RE (from the effective plans, or phased at registration) and actual (₹ crore)."""
    __tablename__ = "pm_capex"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    fy: Mapped[str] = mapped_column(String(7), primary_key=True)
    be: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0)
    re: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0)
    actual: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0)
    # Cumulative expenditure up to the end of the previous FY (Finance enters it; reports' "Expenditure up to FY …").
    # NULL = derive it from the actuals of earlier FYs.
    opening: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))


class PmCapexPlan(Identity, Base):
    __tablename__ = "pm_capex_plans"
    __table_args__ = (UniqueConstraint("organization_id", "fy", "plan_type", "version", name="uq_pm_capex_plan"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    fy: Mapped[str] = mapped_column(String(7))
    plan_type: Mapped[str] = mapped_column(String(2))  # BE / RE
    version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft / approved / locked
    effective: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    approved_by: Mapped[str | None] = mapped_column(String(160))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remarks: Mapped[str] = mapped_column(Text, default="")


class PmCapexRow(Identity, Base):
    __tablename__ = "pm_capex_rows"
    __table_args__ = (Index("ix_pm_capexrows_plan", "plan_id"),)
    plan_id: Mapped[str] = mapped_column(ForeignKey("pm_capex_plans.id", ondelete="CASCADE"))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("pm_capex_rows.id", ondelete="CASCADE"))
    sort: Mapped[int] = mapped_column(Integer, default=0)
    label: Mapped[str] = mapped_column(String(200))
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    months: Mapped[list] = mapped_column(JSON, default=list)  # leaf rows: 12 amounts (₹ crore), April … March


class PmCapexActual(Base):
    __tablename__ = "pm_capex_actuals"
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    fy: Mapped[str] = mapped_column(String(7), primary_key=True)
    m: Mapped[int] = mapped_column(Integer, primary_key=True)  # 0 = April … 11 = March
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 4), default=0)
    updated_by: Mapped[str | None] = mapped_column(String(160))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# ------------------------------------------------------------------ stage 5: NoteSheet & Approval, Contacts
class PmNotesheetFormat(Identity, Base):
    __tablename__ = "pm_notesheet_formats"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    template: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class PmNotesheet(Identity, Base):
    __tablename__ = "pm_notesheets"
    __table_args__ = (UniqueConstraint("organization_id", "ref_no", name="uq_pm_notesheet_ref"), Index("ix_pm_ns_holder", "holder_id", "status"))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    ref_no: Mapped[str] = mapped_column(String(40))  # NS/<YYYY-YYYY>/<NNNN>
    format_id: Mapped[str | None] = mapped_column(String(36))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"))
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(12), default="Draft")  # Draft Pending Returned Approved Rejected Closed
    holder_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PmNotesheetAction(Identity, Base):
    __tablename__ = "pm_notesheet_actions"
    __table_args__ = (Index("ix_pm_nsa_ns", "notesheet_id"),)
    notesheet_id: Mapped[str] = mapped_column(ForeignKey("pm_notesheets.id", ondelete="CASCADE"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    from_id: Mapped[str | None] = mapped_column(String(36))
    to_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str] = mapped_column(Text, default="")


class PmNotesheetTrash(Base):
    __tablename__ = "pm_notesheet_trash"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    notesheet_id: Mapped[str] = mapped_column(ForeignKey("pm_notesheets.id", ondelete="CASCADE"), primary_key=True)
    trashed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    purged: Mapped[bool] = mapped_column(Boolean, default=False)


class PmContact(Identity, Base):
    __tablename__ = "pm_contacts"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    designation: Mapped[str] = mapped_column(String(120), default="")
    dept: Mapped[str] = mapped_column(String(120), default="")
    organisation: Mapped[str] = mapped_column(String(160), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    mobile: Mapped[str] = mapped_column(String(40), default="")
    email: Mapped[str] = mapped_column(String(160), default="")
    category: Mapped[str] = mapped_column(String(30), default="Internal")
    remarks: Mapped[str] = mapped_column(Text, default="")
