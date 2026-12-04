"""Project MM (Material Management / Contract Management): Online A/T Register.

One row per tender → Acceptance of Tender (A/T). Records are never deleted: they are archived,
and every change is kept in mm_at_history. Amounts are in rupees (₹)."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Identity, utcnow


class MmSettings(Base):
    __tablename__ = "mm_settings"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    tender_modes: Mapped[list | None] = mapped_column(JSON)
    departments: Mapped[list | None] = mapped_column(JSON)  # departments whose staff see Project MM; NULL = ["PROJECTS-COMML"]


class MmAtRecord(Identity, Base):
    __tablename__ = "mm_at_records"
    __table_args__ = (UniqueConstraint("organization_id", "sl_no", name="uq_mm_at_slno"), Index("ix_mm_at_officer", "dealing_officer_id"))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    sl_no: Mapped[int] = mapped_column(Integer)
    indent_no: Mapped[str] = mapped_column(String(80))
    indenting_department: Mapped[str] = mapped_column(String(160))
    tender_no: Mapped[str] = mapped_column(String(80))
    tender_date: Mapped[date] = mapped_column(Date)
    bidding_type: Mapped[str] = mapped_column(String(10))  # 1 Part / 2 Part / 3 Part
    last_receipt_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(Text)
    estimate_net: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    estimate_gross: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    sanction_type: Mapped[str] = mapped_column(String(20))
    tender_mode: Mapped[str] = mapped_column(String(30))
    bids_received: Mapped[int | None] = mapped_column(Integer)
    tech_disqualified: Mapped[int | None] = mapped_column(Integer)
    price_bids_opened: Mapped[int | None] = mapped_column(Integer)
    l1_awarded: Mapped[str | None] = mapped_column(String(3))
    at_no: Mapped[str | None] = mapped_column(String(80))
    at_date: Mapped[date | None] = mapped_column(Date)
    contractor: Mapped[str | None] = mapped_column(String(200))
    order_net: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    order_gross: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    delivery_date: Mapped[date | None] = mapped_column(Date)
    negotiation: Mapped[str | None] = mapped_column(String(3))
    negotiation_savings: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    msme: Mapped[str | None] = mapped_column(String(3))
    integrity_pact: Mapped[str | None] = mapped_column(String(3))  # Yes / No / N/A
    ip_bidders: Mapped[int | None] = mapped_column(Integer)
    dealing_officer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    # Project-wise A/T: the company Project List project this tender belongs to, and the approved
    # schedule. Issuing the A/T moves the project to Project Monitoring → Ongoing Projects.
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    schedule_count: Mapped[int | None] = mapped_column(Integer)
    schedule_unit: Mapped[str | None] = mapped_column(String(6))  # Month / Week
    # Several dates per date column: field -> [{date, note, at, by}] (revised values kept automatically,
    # extra dates added with a note). The column itself holds the current date.
    date_log: Mapped[dict | None] = mapped_column(JSON)
    # Subjective notes; every entry starts with "[dd-mm-yyyy hh:mm]".
    remarks: Mapped[str | None] = mapped_column(Text)
    # 2026-11-28: contractor and L-1 bidder from the Vendor Master; bid validity date.
    vendor_id: Mapped[str | None] = mapped_column(ForeignKey("mm_vendors.id"))
    l1_vendor_id: Mapped[str | None] = mapped_column(ForeignKey("mm_vendors.id"))
    bid_validity_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="Active")  # Active / Archived
    archive_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer, default=1)


class MmIndent(Identity, Base):
    """Summary Indent Progress (the user's "Summary Indent Progress MM Projects" sheet): one row per indent / PR,
    from receipt to A/T. Dates may hold several values (date_log); values an import could not read sit in raw."""
    __tablename__ = "mm_indents"
    __table_args__ = (UniqueConstraint("organization_id", "sl_no", name="uq_mm_indents_slno"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    sl_no: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text)
    indenting_department: Mapped[str] = mapped_column(String(160), default="")
    dealing_officer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    do_code: Mapped[str | None] = mapped_column(String(20))  # DO initials as in the sheet
    indent_no: Mapped[str] = mapped_column(String(80), default="")  # Indent No. / PR No.
    received_date: Mapped[date | None] = mapped_column(Date)
    estimate: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))  # LCNITC, ₹
    estimate_note: Mapped[str | None] = mapped_column(String(60))  # e.g. "Not Applicable"
    nit_date: Mapped[date | None] = mapped_column(Date)
    sch_tod: Mapped[date | None] = mapped_column(Date)
    act_tod: Mapped[date | None] = mapped_column(Date)
    price_bid_date: Mapped[date | None] = mapped_column(Date)  # RA / price bid opening
    bid_validity_date: Mapped[date | None] = mapped_column(Date)
    at_date: Mapped[date | None] = mapped_column(Date)
    order_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))  # net of ITC, ₹
    agency: Mapped[str | None] = mapped_column(String(200))
    remarks: Mapped[str | None] = mapped_column(Text)  # present status / remarks, dated entries
    date_log: Mapped[dict | None] = mapped_column(JSON)
    raw: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(10), default="Active")
    archive_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer, default=1)


class MmIndentHistory(Identity, Base):
    __tablename__ = "mm_indent_history"
    record_id: Mapped[str] = mapped_column(ForeignKey("mm_indents.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    by_id: Mapped[str | None] = mapped_column(String(36))
    by_name: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(30))
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    remark: Mapped[str] = mapped_column(Text, default="")


class MmDelegation(Identity, Base):
    """A Dealing Officer's nomination of someone to update their A/T records (e.g. during leave).
    The officer (or Admin) can withdraw it at any time; rows are never deleted."""
    __tablename__ = "mm_delegations"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    officer_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    delegate_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    from_date: Mapped[date] = mapped_column(Date)
    to_date: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[str | None] = mapped_column(String(36))
    revoke_reason: Mapped[str | None] = mapped_column(Text)


class PageVisibility(Base):
    """Admin's choice of which roles see a menu page (tab). No row = everyone with access to the module."""
    __tablename__ = "page_visibility"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), primary_key=True)
    path: Mapped[str] = mapped_column(String(120), primary_key=True)
    restricted: Mapped[bool] = mapped_column(Boolean, default=False)
    role_ids: Mapped[list] = mapped_column(JSON, default=list)
    updated_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# ------------------------------------------------------------------ Revised hierarchical structure (2026-11-28)
# Project Registration → Project Stage Management (the pm_approval_values of Project Monitoring, items 1–38)
# → Online A/T Register → Indent Summary / Timeline & MIS (read-only). Every value is entered once.
class MmProject(Base):
    """Project Registration (Project MM): the master data of an indent / PR. One row per company project;
    the project itself (name, description, indenting department) is the shared Project List row."""
    __tablename__ = "mm_projects"
    __table_args__ = (UniqueConstraint("organization_id", "indent_no", name="uq_mm_projects_indent"),
                      UniqueConstraint("organization_id", "sl_no", name="uq_mm_projects_slno"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    sl_no: Mapped[int] = mapped_column(Integer)
    indent_no: Mapped[str] = mapped_column(String(80))  # Indent No. / PR No. (unique key)
    indenting_department: Mapped[str] = mapped_column(String(160))
    spoc_department_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    spoc_employee_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    project_type: Mapped[str] = mapped_column(String(20))  # Plant AMR / Corporate AMR
    sanction_type: Mapped[str] = mapped_column(String(30))
    tender_mode: Mapped[str | None] = mapped_column(String(30))
    estimate_itc: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    basic_estimate: Mapped[Decimal] = mapped_column(Numeric(18, 2))  # ₹, net of ITC
    gst_category: Mapped[str] = mapped_column(String(80))  # GST Master category
    received_date: Mapped[date] = mapped_column(Date)
    dealing_officer_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    # Final Freeze Rule: set when the Stage-II Cost is entered; changed only by an approved revision.
    final_estimate: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    final_gst_rate: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    frozen_by: Mapped[str | None] = mapped_column(String(160))
    remarks: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(36))
    version: Mapped[int] = mapped_column(Integer, default=1)


class MmGstRate(Identity, Base):
    """GST Master: a rate per category with its effective date. A revision adds a row (with the reason);
    earlier rows are kept. The rate in effect on a day is the latest active row effective on or before it."""
    __tablename__ = "mm_gst_rates"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    category: Mapped[str] = mapped_column(String(80))
    rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    effective_from: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str] = mapped_column(String(160), default="")
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[str | None] = mapped_column(String(160))


class MmVendor(Identity, Base):
    """Vendor Master: contractors / suppliers chosen in the Online A/T Register."""
    __tablename__ = "mm_vendors"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_mm_vendors_name"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    gstin: Mapped[str | None] = mapped_column(String(15))
    msme: Mapped[str] = mapped_column(String(3), default="No")  # Yes / No
    msme_no: Mapped[str | None] = mapped_column(String(40))
    contact_person: Mapped[str | None] = mapped_column(String(120))
    mobile: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    address: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(160))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(160))


class MmEstimateRevision(Identity, Base):
    """Authorised revision of a frozen (final approved) estimate: requested with a reason, then approved or
    rejected by an authoriser. Approval changes the final estimate and the Stage-II Cost."""
    __tablename__ = "mm_estimate_revisions"
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    old_value: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    new_value: Mapped[Decimal] = mapped_column(Numeric(18, 2))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), default="Pending")  # Pending / Approved / Rejected
    requested_by: Mapped[str] = mapped_column(String(160))
    requested_by_id: Mapped[str | None] = mapped_column(String(36))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_by: Mapped[str | None] = mapped_column(String(160))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)


class MmChainHistory(Identity, Base):
    """Audit trail of Project Registration, Stage Management and revisions (per project)."""
    __tablename__ = "mm_chain_history"
    __table_args__ = (Index("ix_mm_chain_history_project", "project_id"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    by_id: Mapped[str | None] = mapped_column(String(36))
    by_name: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(60))
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    remark: Mapped[str] = mapped_column(Text, default="")


class MmAtHistory(Identity, Base):
    __tablename__ = "mm_at_history"
    __table_args__ = (Index("ix_mm_at_history_record", "record_id"),)
    record_id: Mapped[str] = mapped_column(ForeignKey("mm_at_records.id"))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    by_id: Mapped[str | None] = mapped_column(String(36))
    by_name: Mapped[str] = mapped_column(String(160))
    action: Mapped[str] = mapped_column(String(30))  # Created / Updated / Archived / Restored
    changes: Mapped[dict] = mapped_column(JSON, default=dict)  # field -> [old, new]
    remark: Mapped[str] = mapped_column(Text, default="")
