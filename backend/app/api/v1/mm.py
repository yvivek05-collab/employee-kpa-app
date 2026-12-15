"""Project MM → Online A/T Register (tender to Acceptance of Tender), per the user's spec
(docs/specs/online-at-register.md).

Access
* Company administrators: everything.
* Staff of the Project MM departments (default PROJECTS-COMML) open the module; what they can do
  comes from their role's permissions (Users & Roles): mm.atr.view / create / edit / all / archive.
  Templates: Data Entry User, Dealing Officer, Department Head, Admin.
* Records: "all" (Department Head, Admin) sees every record; everyone else sees the records they
  created or that are assigned to them as Dealing Officer, plus consolidated department totals.
* No permanent deletion: records are archived / restored, and every change is kept in history."""
from __future__ import annotations

import io
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field, model_validator
from sqlalchemy import select, func, or_
from app.services.department_directory import department_choices
from app.api.v1.auth import ok
from app.core.permissions import current_user, scopes
from app.db.session import get_db
from app.models import Employee, MmAtHistory, MmAtRecord, MmDelegation, MmSettings, Organization, OrganizationNode, Permission, Role, RolePermission, User
from app.schemas.foundation import Input
from app.services import performance
from app.services.audit import record as audit

router = APIRouter(prefix="/mm", tags=["Project MM – A/T Register"])

SANCTION_TYPES = ["AMR", "Corporate AMR", "KFW", "Non-Plan", "Revenue"]
TENDER_MODES = ["MoU", "GEM", "mj-Pro-OTE", "Gem-OTE", "OTE", "LTE", "STE-P", "STE-NP", "Nomination", "IPTR", "Regularising Order"]
BIDDING_TYPES = ["1 Part", "2 Part", "3 Part"]
YES_NO = ["Yes", "No"]
IP_OPTIONS = ["Yes", "No", "N/A"]
STATUSES = ["Tendered", "Technical Evaluation", "Price Bid Opened", "A/T Issued"]
# mm.revision.approve (2026-11-28): authorise revisions of a frozen (final approved) estimate and the GST Master.
CODES = ["mm.atr.view", "mm.atr.create", "mm.atr.edit", "mm.atr.all", "mm.atr.archive", "mm.approval.edit", "mm.revision.approve"]
TEMPLATES = {
    "Data Entry User": ["mm.atr.view", "mm.atr.create", "mm.atr.edit", "mm.approval.edit"],
    "Dealing Officer": ["mm.atr.view", "mm.atr.edit", "mm.approval.edit"],
    "Department Head": ["mm.atr.view", "mm.atr.all", "mm.approval.edit", "mm.revision.approve"],
    "Admin": CODES,
}
DEFAULT_DEPARTMENTS = ["PROJECTS-COMML"]
# Columns in the exact order of the spec: (key, header)
COLUMNS = [
    ("sl_no", "Sl. No."), ("indent_no", "Indent No."), ("indenting_department", "Indenting Department"), ("tender_no", "Tender No."),
    ("tender_date", "Tender Date"), ("bidding_type", "Type of Bidding"), ("last_receipt_date", "Last Date of Receipt of Tender"),
    ("description", "Description"), ("estimate_net", "Estimate – Net of ITC (₹)"), ("estimate_gross", "Gross Estimate – Including GST (₹)"),
    ("sanction_type", "Type of Sanction"), ("tender_mode", "Mode of Tender"), ("bids_received", "No. of Bids Received"),
    ("tech_disqualified", "No. of Parties Not Qualified After Technical Evaluation"), ("price_bids_opened", "No. of Price Bids Opened"),
    ("l1_awarded", "Whether Contract Awarded to L-1?"), ("at_no", "A/T No."), ("at_date", "A/T Date"), ("contractor", "Contractor / Supplier Name"),
    ("order_net", "Order Value – Net of ITC (₹)"), ("order_gross", "Gross Order Value – Including GST (₹)"),
    ("delivery_date", "Delivery / Contract Validity Date"), ("negotiation", "Negotiation Conducted?"),
    ("negotiation_savings", "Savings Obtained Through Negotiation (₹)"), ("msme", "MSME Applicable?"),
    ("integrity_pact", "Integrity Pact Signed / No. of Bidders"),
    # 2026-11-19: subjective notes (each entry dated) and the time stamp of the last change.
    ("remarks", "Remarks"), ("last_change", "Last Change (Date & Time)"),
]
DATE_FIELDS = ["tender_date", "last_receipt_date", "at_date", "delivery_date"]
SUBJECTIVE = ["description", "remarks"]
STAMP_RE = __import__("re").compile(r"^\[\d{2}-\d{2}-\d{4} \d{2}:\d{2}\]")
EDITABLE = ["indent_no", "indenting_department", "tender_no", "tender_date", "bidding_type", "last_receipt_date", "description",
            "estimate_net", "estimate_gross", "sanction_type", "tender_mode", "bids_received", "tech_disqualified", "price_bids_opened",
            "l1_awarded", "at_no", "at_date", "contractor", "order_net", "order_gross", "delivery_date", "negotiation",
            "negotiation_savings", "msme", "integrity_pact", "ip_bidders", "dealing_officer_id",
            "project_id", "schedule_count", "schedule_unit", "remarks", "vendor_id", "l1_vendor_id", "bid_validity_date"]
now = lambda: datetime.now(timezone.utc)  # noqa: E731
F = lambda v: float(v) if v is not None else None  # noqa: E731


# ------------------------------------------------------------------ access
def mm_departments(db, org) -> list[str]:
    st = db.get(MmSettings, org)
    return list(st.departments) if st and st.departments else list(DEFAULT_DEPARTMENTS)


class MmAccess:
    def __init__(self, db, user):
        self.user, self.id, self.name = user, user.id, user.full_name
        self.org = user.organization_id
        self.admin = bool(user.is_super_admin) or "organization" in scopes(user, "admin.users")
        own = {p.permission.code for g in user.grants for p in g.role.permissions if p.permission.code.startswith("mm.")}
        self.codes = set(CODES) if self.admin else own
        self.in_department = False
        if user.employee_id:
            emp = db.get(Employee, user.employee_id)
            dept = db.get(OrganizationNode, emp.department_id) if emp and emp.department_id else None
            names = {d.strip().casefold() for d in mm_departments(db, self.org)}
            while dept is not None and not self.in_department:  # the department or any parent unit
                self.in_department = dept.name.strip().casefold() in names or (dept.code or "").casefold() in names
                dept = db.get(OrganizationNode, dept.parent_id) if dept.parent_id else None
        self.today = performance.today(db, user)
        # Hierarchy (2026-11-19): users whose employees report to me, at any depth, in the chart in effect.
        self.team: set[str] = set()
        if user.employee_id and not self.admin:
            from app.api.v1.people import chart_edges, subordinates
            below = subordinates(chart_edges(db, user)[1], user.employee_id)
            if below:
                self.team = set(db.scalars(select(User.id).where(User.organization_id == self.org, User.employee_id.in_(below))))
        # Leave nominations: Dealing Officers who nominated me to update their records (active today).
        self.delegated_from: set[str] = set(db.scalars(select(MmDelegation.officer_id).where(
            MmDelegation.organization_id == self.org, MmDelegation.delegate_id == self.id, MmDelegation.is_active.is_(True),
            MmDelegation.from_date <= self.today, or_(MmDelegation.to_date.is_(None), MmDelegation.to_date >= self.today))))
        from app.models import MmIndent
        self.team_records = bool(self.team) and any(db.scalar(select(M.id).where(
            M.organization_id == self.org, or_(M.dealing_officer_id.in_(self.team), M.created_by.in_(self.team))).limit(1)) is not None
            for M in (MmAtRecord, MmIndent))

    def has(self, code: str) -> bool:
        return self.admin or code in self.codes

    @property
    def can_open(self) -> bool:
        return self.admin or bool(self.codes) or self.in_department or bool(self.delegated_from) or self.team_records

    @property
    def all(self) -> bool:
        return self.has("mm.atr.all")

    def visible(self, M=None):
        """Own register (created / dealing officer), the registers of everyone below me in the reporting
        hierarchy, and the registers of officers who nominated me; "all" (Admin, Department Head) sees every record.
        M: the register model (A/T Register by default, or Summary Indent Progress)."""
        M = M or MmAtRecord
        base = M.organization_id == self.org
        if self.all:
            return base
        mine = [M.created_by == self.id, M.dealing_officer_id == self.id]
        if self.team:
            mine += [M.dealing_officer_id.in_(self.team), M.created_by.in_(self.team)]
        if self.delegated_from:
            mine.append(M.dealing_officer_id.in_(self.delegated_from))
        return base & or_(*mine)

    def acting_for(self, r) -> str | None:
        """The officer I update this record for under a leave nomination, if that is my only right to edit it."""
        if r.dealing_officer_id in self.delegated_from and r.dealing_officer_id != self.id and r.created_by != self.id:
            return r.dealing_officer_id
        return None

    def can_edit(self, r) -> bool:
        if r.status != "Active":
            return False
        if r.dealing_officer_id and r.dealing_officer_id in self.delegated_from:
            return True  # nominated by the Dealing Officer
        if not self.has("mm.atr.edit"):
            return False
        # Officers higher in the hierarchy see their team's records (view only) unless they hold "all".
        return self.all or r.dealing_officer_id == self.id or r.created_by == self.id


def mm_access(user=Depends(current_user), db=Depends(get_db, scope="function")) -> MmAccess:
    a = MmAccess(db, user)
    if not a.can_open:
        raise HTTPException(403, "Project MM is available to the Project MM departments and roles with A/T Register access")
    return a


# ------------------------------------------------------------------ record helpers
def officers(db, org) -> list[dict]:
    out = []
    for u in db.scalars(select(User).where(User.organization_id == org, User.is_active.is_(True), User.is_super_admin.is_(False)).order_by(User.full_name)):
        codes = {p.permission.code for g in u.grants for p in g.role.permissions}
        if "mm.atr.edit" in codes or "organization" in scopes(u, "admin.users"):
            out.append({"id": u.id, "name": u.full_name})
    return out


def tender_status(r: MmAtRecord) -> str:
    if r.at_no and r.at_date:
        return "A/T Issued"
    if r.price_bids_opened:
        return "Price Bid Opened"
    if r.bids_received:
        return "Technical Evaluation"
    return "Tendered"


def row_json(r: MmAtRecord, a: MmAccess, names: dict, today: date) -> dict:
    d = {k: getattr(r, k, None) for k, _ in COLUMNS}
    for k in ("estimate_net", "estimate_gross", "order_net", "order_gross", "negotiation_savings"):
        d[k] = F(d[k])
    for k in ("tender_date", "last_receipt_date", "at_date", "delivery_date"):
        d[k] = d[k].isoformat() if d[k] else None
    d.update({
        "id": r.id, "ip_bidders": r.ip_bidders, "status": r.status, "archive_reason": r.archive_reason, "version": r.version,
        "dealing_officer_id": r.dealing_officer_id, "dealing_officer": names.get(r.dealing_officer_id),
        "savings_estimate": F(r.estimate_net - r.order_net) if r.order_net is not None and r.estimate_net is not None else None,
        "tender_status": tender_status(r), "at_pending": not (r.at_no and r.at_date),
        "overdue": bool(r.status == "Active" and r.delivery_date and r.delivery_date < today),
        "created_at": r.created_at.isoformat() if r.created_at else None, "created_by": names.get(r.created_by),
        "updated_at": r.updated_at.isoformat() if r.updated_at else None, "updated_by": names.get(r.updated_by),
        "can_edit": a.can_edit(r), "can_archive": a.has("mm.atr.archive"),
        "project_id": r.project_id, "project": names.get(("project", r.project_id)) if r.project_id else None,
        "schedule_count": r.schedule_count, "schedule_unit": r.schedule_unit,
        "remarks": r.remarks, "date_log": r.date_log or {},
        "vendor_id": r.vendor_id, "l1_vendor_id": r.l1_vendor_id,
        "bid_validity_date": r.bid_validity_date.isoformat() if r.bid_validity_date else None,
        "last_change": r.updated_at.isoformat() if r.updated_at else None, "last_change_by": names.get(r.updated_by),
        "acting_for": names.get(a.acting_for(r)) if a.acting_for(r) else None,
        "access": "own" if (r.dealing_officer_id == a.id or r.created_by == a.id) else "nominated" if r.dealing_officer_id in a.delegated_from
                  else "all" if a.all else "team",
    })
    return d


def user_names(db, org) -> dict:
    """User id -> name, plus ("project", id) -> "Project ID · name" for project labels."""
    from app.models import PmProject, Project
    out: dict = {u.id: u.full_name for u in db.scalars(select(User).where(User.organization_id == org))}
    nos = {m.project_id: m.business_no for m in db.scalars(select(PmProject).where(PmProject.organization_id == org))}
    for pid, name in db.execute(select(Project.id, Project.name).where(Project.organization_id == org)).all():
        out[("project", pid)] = f"{nos[pid]} · {name}" if pid in nos else name
    return out


def check_reference(db, org, project_id, value, *, procurement=False):
    """Called under the organization write lock by project-number entry points."""
    from app.models import MmProject, PmProject
    if not value:
        return
    sources = [(PmProject, PmProject.po_no), (MmAtRecord, MmAtRecord.at_no)] if procurement else [
        (PmProject, PmProject.pr_no), (MmProject, MmProject.indent_no)]
    for model, field in sources:
        query = select(model.project_id).where(model.organization_id == org,
            model.project_id.is_not(None), func.lower(func.trim(field)) == value.strip().lower())
        if project_id:
            query = query.where(model.project_id != project_id)
        if db.scalar(query.limit(1)):
            raise HTTPException(409, "This project reference belongs to another project")


def check_project(db, a: "MmAccess", project_id):
    from app.models import Project
    if project_id:
        p = db.get(Project, project_id)
        if not p or p.organization_id != a.org or not p.is_active:
            raise HTTPException(422, "Choose an active project from the company Project List")


def activate_project(db, a: "MmAccess", r: MmAtRecord) -> str | None:
    """A/T issued for a project: the A/T (LOA) date becomes the effective start date, the planned
    completion is calculated from the approved schedule, and the project moves to Project
    Monitoring → Ongoing Projects (DPR, S-Curve, CAPEX and dashboards). Returns a message."""
    if not (r.project_id and r.at_no and r.at_date and r.schedule_count and r.schedule_unit):
        return None
    from app.models import PmProject, PmHistory, PmProgressLog, Project
    from app.api.v1.project_contract import completion
    from app.api.v1.monitoring import materialize, sync_project, cost_cr
    from app.services import monitoring_rules as R
    from app.services.monitoring_capex import seed_project_capex
    p = db.get(Project, r.project_id)
    materialize(db, a.org, a.today)
    pm = db.get(PmProject, p.id)
    finish = completion(r.at_date, r.schedule_count, r.schedule_unit)
    p.loa_date, p.start_date, p.planned_completion_date = r.at_date, r.at_date, finish
    p.schedule_count, p.schedule_unit = r.schedule_count, r.schedule_unit
    if r.contractor and not p.contractor:
        p.contractor = r.contractor
    p.updated_by = a.id
    moved = False
    if pm and not pm.dropped and pm.stage < R.ONGOING:
        old = R.STAGES[pm.stage]
        pm.stage = R.ONGOING
        db.add(PmHistory(organization_id=a.org, project_id=p.id, on_date=a.today, from_stage=old, to_stage=R.STAGES[R.ONGOING],
                         action=f"A/T {r.at_no} issued – moved to Ongoing", by_name=a.name,
                         remark=f"A/T date {r.at_date:%d-%m-%Y}; approved schedule {r.schedule_count} {r.schedule_unit.lower()}(s)"))
        if not db.scalar(select(PmProgressLog.id).where(PmProgressLog.project_id == p.id).limit(1)):
            db.add(PmProgressLog(project_id=p.id, on_date=a.today, pct=Decimal(0)))
        moved = True
    if pm:
        sync_project(db, p, pm, a.today)
    db.flush()
    seed_project_capex(db, p.id, cost_cr(p), p.start_date, p.planned_completion_date)
    return (f"Project moved to Project Monitoring → Ongoing Projects (start {r.at_date:%d-%m-%Y}, planned completion {finish:%d-%m-%Y})"
            if moved else f"Project schedule updated: start {r.at_date:%d-%m-%Y}, planned completion {finish:%d-%m-%Y}")


class DateNote(Input):
    date: date
    note: str = Field(default="", max_length=200)


def local_stamp(db, a) -> str:
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(db.get(Organization, a.org).timezone)
    return datetime.now(tz).strftime("[%d-%m-%Y %H:%M]")


def stamp_text(old: str | None, new: str | None, stamp: str) -> str | None:
    """Subjective columns: every new entry starts with today's date and time. Text appended to an
    existing entry becomes a new dated line; a first entry gets the stamp in front."""
    if not new or not new.strip():
        return new
    new = new.rstrip()
    old = (old or "").rstrip()
    if not old:
        return new if STAMP_RE.match(new) else f"{stamp} {new.lstrip()}"
    if new.startswith(old) and len(new) > len(old):
        added = new[len(old):].strip()
        return new if not added or STAMP_RE.match(added) else f"{old}\n{stamp} {added}"
    return new


def log_dates(r: MmAtRecord, a, changes: dict, extra: dict | None, when: str):
    """Keep every date of a date column: a revised date keeps the earlier value; extra dates are added with a note."""
    log = {k: list(v) for k, v in (r.date_log or {}).items()}
    for k in DATE_FIELDS:
        if k in changes and changes[k][0]:
            log.setdefault(k, []).append({"date": changes[k][0], "note": "Earlier date (revised)", "at": when, "by": a.name})
    for k, items in (extra or {}).items():
        for it in items:
            log.setdefault(k, []).append({"date": it.date.isoformat(), "note": it.note.strip(), "at": when, "by": a.name})
            changes.setdefault(f"{k} (additional date)", [None, f"{it.date.isoformat()} {it.note.strip()}".strip()])
    r.date_log = log


class RecordIn(Input):
    indent_no: str = Field(min_length=1, max_length=80)
    indenting_department: str = Field(min_length=1, max_length=160)
    tender_no: str = Field(min_length=1, max_length=80)
    tender_date: date
    bidding_type: Literal["1 Part", "2 Part", "3 Part"]
    last_receipt_date: date
    description: str = Field(min_length=3, max_length=4000)
    estimate_net: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    estimate_gross: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    sanction_type: Literal["AMR", "Corporate AMR", "KFW", "Non-Plan", "Revenue"]
    tender_mode: str = Field(min_length=1, max_length=30)
    bids_received: int | None = Field(default=None, ge=0, le=10000)
    tech_disqualified: int | None = Field(default=None, ge=0, le=10000)
    price_bids_opened: int | None = Field(default=None, ge=0, le=10000)
    l1_awarded: Literal["Yes", "No"] | None = None
    at_no: str | None = Field(default=None, max_length=80)
    at_date: date | None = None
    contractor: str | None = Field(default=None, max_length=200)
    order_net: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    order_gross: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    delivery_date: date | None = None
    negotiation: Literal["Yes", "No"] | None = None
    negotiation_savings: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    msme: Literal["Yes", "No"] | None = None
    integrity_pact: Literal["Yes", "No", "N/A"] | None = None
    ip_bidders: int | None = Field(default=None, ge=0, le=10000)
    dealing_officer_id: str | None = None
    remarks: str | None = Field(default=None, max_length=8000)
    # Additional dates per date column, each with a note (e.g. "Extension-1", "Part delivery").
    extra_dates: dict[Literal["tender_date", "last_receipt_date", "at_date", "delivery_date"], list["DateNote"]] | None = None
    project_id: str | None = None
    schedule_count: int | None = Field(default=None, ge=1, le=1200)
    schedule_unit: Literal["Month", "Week"] | None = None
    # 2026-11-28: Vendor Master links (contractor / L-1 bidder) and the bid validity date.
    vendor_id: str | None = None
    l1_vendor_id: str | None = None
    bid_validity_date: date | None = None
    version: int | None = None

    @model_validator(mode="after")
    def rules(self):
        errs = []
        if self.tender_date > self.last_receipt_date:
            errs.append("Tender Date cannot be later than the Last Date of Receipt of Tender")
        if self.at_date and self.at_date < self.tender_date:
            errs.append("A/T Date cannot be earlier than Tender Date")
        if self.price_bids_opened is not None and (self.bids_received is None or self.price_bids_opened > self.bids_received):
            errs.append("No. of Price Bids Opened cannot exceed No. of Bids Received")
        if self.tech_disqualified is not None and (self.bids_received is None or self.tech_disqualified > self.bids_received):
            errs.append("Technically disqualified parties cannot exceed No. of Bids Received")
        at_given = bool((self.at_no or "").strip() or self.at_date)
        if at_given:
            missing = [label for key, label in [("at_no", "A/T No."), ("at_date", "A/T Date"), ("contractor", "Contractor / Supplier Name"),
                                                ("order_net", "Order Value – Net of ITC"), ("order_gross", "Gross Order Value – Including GST"),
                                                ("delivery_date", "Delivery / Contract Validity Date"), ("l1_awarded", "Whether Contract Awarded to L-1?"),
                                                ("negotiation", "Negotiation Conducted?"), ("msme", "MSME Applicable?"),
                                                ("integrity_pact", "Integrity Pact Signed")]
                       if getattr(self, key) in (None, "")]
            if missing:
                errs.append("When the A/T is issued, also enter: " + ", ".join(missing))
            if self.bids_received is None:
                errs.append("Enter the No. of Bids Received before issuing the A/T")
        if bool(self.schedule_count) != bool(self.schedule_unit):
            errs.append("Enter the approved schedule as a number together with Months or Weeks")
        if at_given and self.project_id and not self.schedule_count:
            errs.append("Enter the approved schedule (months / weeks): issuing the A/T starts the project in Project Monitoring")
        if self.negotiation == "Yes" and self.negotiation_savings is None:
            errs.append("Enter the Savings Obtained Through Negotiation (0 if none)")
        if errs:
            raise ValueError("; ".join(errs))
        if self.negotiation != "Yes":
            self.negotiation_savings = None  # shown only when Negotiation = Yes
        return self


def fetch_linked(db, a: "MmAccess", body: RecordIn, rid: str | None = None):
    """Single-entry rule (2026-11-28): for a project registered in Project MM the project details and the
    estimates are fetched (Dynamic Estimate); the contractor's name / MSME come from the Vendor Master; the
    gross order value and "Awarded to L-1" are calculated. Duplicate Indent / Tender / A/T numbers are blocked."""
    from app.api.v1.mm_chain import live_for_at, gst_rows, gst_rate, with_gst, DEFAULT_GST
    from app.models import MmVendor
    live = live_for_at(db, a.org, [body.project_id], a.today).get(body.project_id) if body.project_id else None
    rate = None
    if live:
        body.indent_no, body.indenting_department = live["indent_no"], live["indenting_department"]
        body.description = live["description"] or body.description
        if live["sanction_type"] in SANCTION_TYPES:
            body.sanction_type = live["sanction_type"]
        body.estimate_net, body.estimate_gross = Decimal(str(live["estimate_net"])), Decimal(str(live["estimate_gross"]))
        rate = Decimal(str(live["gst_rate"])) if live["gst_rate"] is not None else None
        if not body.dealing_officer_id and live["dealing_officer_id"]:
            body.dealing_officer_id = live["dealing_officer_id"]
    for key in ("vendor_id", "l1_vendor_id"):
        vid = getattr(body, key)
        if vid:
            v = db.get(MmVendor, vid)
            if not v or v.organization_id != a.org:
                raise HTTPException(422, "Choose the contractor / L-1 bidder from the Vendor Master")
            if key == "vendor_id":
                body.contractor, body.msme = v.name, v.msme
    if body.vendor_id and body.l1_vendor_id:
        body.l1_awarded = "Yes" if body.vendor_id == body.l1_vendor_id else "No"
    if body.order_net is not None:
        if rate is None:
            rate = gst_rate(gst_rows(db, a.org), DEFAULT_GST[0], a.today)
        body.order_gross = with_gst(body.order_net, rate)
    # Duplicate validation among active records.
    for field, label in (("indent_no", "Indent / PR No."), ("tender_no", "Tender No."), ("at_no", "A/T No.")):
        val = (getattr(body, field) or "").strip()
        if not val:
            continue
        q = select(MmAtRecord.sl_no).where(MmAtRecord.organization_id == a.org, MmAtRecord.status == "Active",
                                           func.lower(getattr(MmAtRecord, field)) == val.lower())
        if rid:
            q = q.where(MmAtRecord.id != rid)
        dup = db.scalar(q.limit(1))
        if dup is not None:
            raise HTTPException(409, f"{label} {val} is already in the A/T Register (Sl. No. {dup})")
    return live


def overlay(db, a: "MmAccess", rows: list[dict]) -> list[dict]:
    """Live values for records of registered projects: Dynamic Estimate, savings, tender dates, vendor details."""
    from app.api.v1.mm_chain import live_for_at
    from app.models import MmVendor
    live = live_for_at(db, a.org, [r.get("project_id") for r in rows], a.today)
    vids = {r.get(k) for r in rows for k in ("vendor_id", "l1_vendor_id") if r.get(k)}
    vendors = {v.id: v for v in db.scalars(select(MmVendor).where(MmVendor.id.in_(vids)))} if vids else {}
    for d in rows:
        lv = live.get(d.get("project_id"))
        d["registered"] = bool(lv)
        if lv:
            d.update({"indent_no": lv["indent_no"], "indenting_department": lv["indenting_department"],
                      "estimate_net": lv["estimate_net"], "estimate_gross": lv["estimate_gross"], "estimate_source": lv["estimate_source"],
                      "estimate_frozen": lv["estimate_frozen"], "gst_rate": lv["gst_rate"], "nit_date": lv["nit_date"],
                      "offer_opening_date": lv["offer_opening_date"], "ra_date": lv["ra_date"], "project_type": lv["project_type"]})
            if d.get("order_net") is not None and lv["estimate_net"] is not None:
                d["savings_estimate"] = round(lv["estimate_net"] - d["order_net"], 2)
        v = vendors.get(d.get("vendor_id"))
        if v:
            d.update({"vendor_gstin": v.gstin, "vendor_msme": v.msme, "vendor_contact": " · ".join(x for x in (v.contact_person, v.mobile, v.email) if x)})
        l1 = vendors.get(d.get("l1_vendor_id"))
        d["l1_bidder"] = l1.name if l1 else None
    return rows


def apply(r: MmAtRecord, body: RecordIn) -> dict:
    changes = {}
    for k in EDITABLE:
        v = getattr(body, k)
        if isinstance(v, str):
            v = v.strip() or None
        old = getattr(r, k)
        if (old.isoformat() if hasattr(old, "isoformat") else (float(old) if isinstance(old, Decimal) else old)) != \
                (v.isoformat() if hasattr(v, "isoformat") else (float(v) if isinstance(v, Decimal) else v)):
            changes[k] = [old.isoformat() if hasattr(old, "isoformat") else (float(old) if isinstance(old, Decimal) else old),
                          v.isoformat() if hasattr(v, "isoformat") else (float(v) if isinstance(v, Decimal) else v)]
            setattr(r, k, v)
    return changes


def check_officer(db, a: MmAccess, officer_id):
    if officer_id and officer_id not in {o["id"] for o in officers(db, a.org)}:
        raise HTTPException(422, "The Dealing Officer must be an active user with A/T Register edit access")


def own_record(db, a: MmAccess, rid) -> MmAtRecord:
    r = db.scalar(select(MmAtRecord).where(MmAtRecord.id == rid, a.visible()))
    if not r:
        raise HTTPException(404, "A/T record not found")
    return r


def project_options(db, a: "MmAccess") -> list[dict]:
    """Company Project List projects with their monitoring stage (for the A/T form and filters)."""
    from app.models import PmProject, Project
    from app.api.v1.monitoring import materialize
    from app.services import monitoring_rules as R
    materialize(db, a.org, a.today)
    pms = {m.project_id: m for m in db.scalars(select(PmProject).where(PmProject.organization_id == a.org))}
    out = []
    for p in db.scalars(select(Project).where(Project.organization_id == a.org, Project.is_active.is_(True)).order_by(Project.name)):
        m = pms.get(p.id)
        out.append({"id": p.id, "code": m.business_no if m else "", "name": p.name,
                    "stage": ("Project Dropped" if m and m.dropped else R.STAGES[m.stage]) if m else (p.lifecycle_status or ""),
                    "ongoing": bool(m and m.stage >= R.ONGOING)})
    return out


@router.get("/tender-progress")
def tender_progress(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Tender Progress Summary: the current tendering status of each project (project-wise A/T details).
    Projects in Formulation / Tendering are shown to Department Head / Admin, and to their own Project Manager."""
    from app.models import Employee as Emp, PmProject, Project
    from app.api.v1.monitoring import materialize
    from app.services import monitoring_rules as R
    materialize(db, a.org, a.today)
    recs: dict[str, list[MmAtRecord]] = {}
    for r in db.scalars(select(MmAtRecord).where(MmAtRecord.organization_id == a.org, MmAtRecord.status == "Active",
                                                 MmAtRecord.project_id.is_not(None))):
        recs.setdefault(r.project_id, []).append(r)
    mine = {r.project_id for r in db.scalars(select(MmAtRecord).where(a.visible(), MmAtRecord.project_id.is_not(None)))}
    pms = {m.project_id: m for m in db.scalars(select(PmProject).where(PmProject.organization_id == a.org))}
    emp_names = {e.id: e.full_name or e.employee_number for e in db.scalars(select(Emp).where(Emp.organization_id == a.org))}
    own_emp = a.user.employee_id
    order = {s: i for i, s in enumerate(STATUSES)}
    rows = []
    for p in db.scalars(select(Project).where(Project.organization_id == a.org, Project.is_active.is_(True)).order_by(Project.name)):
        m = pms.get(p.id)
        pre = bool(m and not m.dropped and m.stage < R.ONGOING)
        lst = recs.get(p.id, [])
        if not (pre or lst):
            continue
        if not (a.all or (own_emp and p.manager_id == own_emp) or p.id in mine):
            continue
        st = max((tender_status(r) for r in lst), key=lambda s: order[s], default="Not yet tendered")
        issued = [r for r in lst if r.at_no and r.at_date]
        last = max(issued, key=lambda r: r.at_date) if issued else None
        rows.append({"project_id": p.id, "code": m.business_no if m else "", "name": p.name, "pm": emp_names.get(p.manager_id),
                     "stage": ("Project Dropped" if m and m.dropped else R.STAGES[m.stage]) if m else (p.lifecycle_status or ""),
                     "in_monitoring": bool(m and m.stage >= R.ONGOING), "tenders": len(lst),
                     "status_counts": {s: sum(1 for r in lst if tender_status(r) == s) for s in STATUSES}, "tender_status": st,
                     "estimate_net": round(sum(float(r.estimate_net or 0) for r in lst), 2),
                     "order_gross": round(sum(float(r.order_gross or 0) for r in issued), 2), "at_issued": len(issued),
                     "last_at_no": last.at_no if last else None, "last_at_date": last.at_date.isoformat() if last else None,
                     "start": p.start_date.isoformat() if p.start_date else None,
                     "finish": p.planned_completion_date.isoformat() if p.planned_completion_date else None,
                     "schedule": f"{p.schedule_count} {p.schedule_unit.lower()}(s)" if p.schedule_count and p.schedule_unit else None})
    return ok({"rows": rows, "statuses": STATUSES})


# ------------------------------------------------------------------ session, options, settings
def tender_modes(db, org):
    settings = db.get(MmSettings, org)
    return settings.tender_modes if settings and settings.tender_modes is not None else TENDER_MODES


class TenderModesIn(Input):
    modes: list[str] = Field(max_length=150)


@router.put("/tender-modes")
def save_tender_modes(body: TenderModesIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Administrator access required")
    modes = [m.strip() for m in body.modes]
    if any(not m or len(m) > 30 for m in modes) or len(set(m.casefold() for m in modes)) != len(modes):
        raise HTTPException(422, "Enter unique mode names of 1 to 30 characters")
    performance.lock(db, a.user)
    previous = tender_modes(db, a.org)
    settings = db.get(MmSettings, a.org) or MmSettings(organization_id=a.org)
    settings.tender_modes = modes
    db.add(settings)
    audit(db, request, a.user, "mm.tender_modes_updated", a.user, old={"modes": previous}, new={"modes": modes})
    return ok(modes, "Tender modes saved")


@router.get("/me")
def me(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    depts = list(dict.fromkeys(row['name'] for row in department_choices(db, a.org)))
    return ok({"admin": a.admin, "codes": sorted(a.codes), "all": a.all, "inDepartment": a.in_department,
               "canCreate": a.has("mm.atr.create"), "canArchive": a.has("mm.atr.archive"), "userId": a.id,
               "options": {"sanction": SANCTION_TYPES, "mode": tender_modes(db, a.org), "bidding": BIDDING_TYPES, "yesNo": YES_NO,
                           "ip": IP_OPTIONS, "status": STATUSES, "departments": depts},
               "officers": officers(db, a.org), "columns": [{"key": k, "label": l} for k, l in COLUMNS],
               "projects": project_options(db, a),
               "mmDepartments": mm_departments(db, a.org), "today": a.today.isoformat(),
               # Visibility in the hierarchy and leave nominations (2026-11-19).
               "teamRecords": bool(a.team_records), "canNominate": a.admin or a.has("mm.atr.edit"),
               "nominatedBy": sorted(n for n in (user_names(db, a.org).get(u) for u in a.delegated_from) if n)})


class SettingsIn(Input):
    departments: list[str] = Field(min_length=1, max_length=20)


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Only a company administrator can change Project MM settings")
    st = db.get(MmSettings, a.org) or MmSettings(organization_id=a.org)
    db.add(st)
    st.departments = sorted({d.strip() for d in body.departments if d.strip()})
    db.flush()
    audit(db, request, a.user, "mm.settings_saved", db.get(Organization, a.org), new={"departments": st.departments})
    return ok({"departments": st.departments}, "Settings saved")


@router.get("/permissions")
def permissions(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Only a company administrator can manage A/T Register roles")
    roles = [{"id": r.id, "name": r.name, "codes": sorted(p.permission.code for p in r.permissions if p.permission.code.startswith("mm."))}
             for r in db.scalars(select(Role).where(Role.organization_id == a.org).order_by(Role.name))]
    return ok({"codes": CODES, "templates": TEMPLATES, "roles": roles})


class CodesIn(Input):
    codes: list[str]


@router.put("/permissions/{role_id}")
def set_permissions(role_id: str, body: CodesIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Only a company administrator can manage A/T Register roles")
    role = db.get(Role, role_id)
    if not role or role.organization_id != a.org:
        raise HTTPException(404, "Role not found")
    wanted = set(body.codes)
    if wanted - set(CODES):
        raise HTTPException(422, "Unknown permission")
    perms = {p.code: p for p in db.scalars(select(Permission).where(Permission.code.in_(CODES)))}
    for c in wanted - set(perms):
        perms[c] = Permission(code=c)
        db.add(perms[c])
    db.flush()
    current = {p.permission.code: p for p in role.permissions if p.permission.code.startswith("mm.")}
    for c, link in current.items():
        if c not in wanted:
            db.delete(link)
    for c in wanted - set(current):
        db.add(RolePermission(role_id=role.id, permission_id=perms[c].id))
    db.flush()
    audit(db, request, a.user, "mm.permissions_saved", role, old={"codes": sorted(current)}, new={"codes": sorted(wanted)})
    return ok({"id": role.id, "codes": sorted(wanted)}, f"A/T Register access saved for {role.name}")


# ------------------------------------------------------------------ filters
def filtered(db, a: MmAccess, scope: str = "mine", dept: str | None = None, tender_from: date | None = None, tender_to: date | None = None,
             at_from: date | None = None, at_to: date | None = None, mode: str | None = None, sanction: str | None = None,
             contractor: str | None = None, msme: str | None = None, l1: str | None = None, ip: str | None = None,
             q: str | None = None, archived: bool = False, project: str | None = None):
    cond = (MmAtRecord.organization_id == a.org) if scope == "department" else a.visible()
    query = select(MmAtRecord).where(cond)
    if project:
        query = query.where(MmAtRecord.project_id == project)
    query = query.where(MmAtRecord.status == ("Archived" if archived else "Active"))
    if dept:
        query = query.where(MmAtRecord.indenting_department == dept)
    if tender_from:
        query = query.where(MmAtRecord.tender_date >= tender_from)
    if tender_to:
        query = query.where(MmAtRecord.tender_date <= tender_to)
    if at_from:
        query = query.where(MmAtRecord.at_date >= at_from)
    if at_to:
        query = query.where(MmAtRecord.at_date <= at_to)
    if mode:
        query = query.where(MmAtRecord.tender_mode == mode)
    if sanction:
        query = query.where(MmAtRecord.sanction_type == sanction)
    if contractor:
        query = query.where(MmAtRecord.contractor.ilike(f"%{contractor.strip()}%"))
    if msme:
        query = query.where(MmAtRecord.msme == msme)
    if l1:
        query = query.where(MmAtRecord.l1_awarded == l1)
    if ip:
        query = query.where(MmAtRecord.integrity_pact == ip)
    if q:
        t = f"%{q.strip()}%"
        query = query.where(or_(MmAtRecord.indent_no.ilike(t), MmAtRecord.tender_no.ilike(t), MmAtRecord.description.ilike(t),
                                MmAtRecord.at_no.ilike(t), MmAtRecord.contractor.ilike(t)))
    return list(db.scalars(query.order_by(MmAtRecord.sl_no)))


class Filters:
    def __init__(self, dept: str | None = None, tender_from: date | None = None, tender_to: date | None = None, at_from: date | None = None,
                 at_to: date | None = None, mode: str | None = None, sanction: str | None = None, contractor: str | None = Query(None, max_length=100),
                 msme: str | None = None, l1: str | None = None, ip: str | None = None, q: str | None = Query(None, max_length=100),
                 archived: bool = False, project: str | None = None):
        self.kw = dict(dept=dept, tender_from=tender_from, tender_to=tender_to, at_from=at_from, at_to=at_to, mode=mode, sanction=sanction,
                       contractor=contractor, msme=msme, l1=l1, ip=ip, q=q, archived=archived, project=project)


# ------------------------------------------------------------------ register
@router.get("/records")
def records(fl: Filters = Depends(), a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.has("mm.atr.view") and not a.in_department and not a.delegated_from and not a.team_records:
        raise HTTPException(403, "Your role cannot view A/T records")
    if fl.kw["archived"] and not a.has("mm.atr.archive"):
        raise HTTPException(403, "Only users who can archive records can see the archive")
    names = user_names(db, a.org)
    return ok(overlay(db, a, [row_json(r, a, names, a.today) for r in filtered(db, a, **fl.kw)]))


@router.get("/records/{rid}")
def record_detail(rid: str, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    r = own_record(db, a, rid)
    names = user_names(db, a.org)
    out = overlay(db, a, [row_json(r, a, names, a.today)])[0]
    out["history"] = [{"at": h.at.isoformat(), "by": h.by_name, "action": h.action, "changes": h.changes, "remark": h.remark}
                      for h in db.scalars(select(MmAtHistory).where(MmAtHistory.record_id == rid).order_by(MmAtHistory.at.desc()))]
    return ok(out)


def history(db, a: MmAccess, r: MmAtRecord, action: str, changes: dict | None = None, remark: str = ""):
    db.add(MmAtHistory(record_id=r.id, at=now(), by_id=a.id, by_name=a.name, action=action, changes=changes or {}, remark=remark))


@router.post("/records", status_code=201)
def create(body: RecordIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.has("mm.atr.create"):
        raise HTTPException(403, "Your role cannot add A/T records")
    performance.lock(db, a.user)  # serialises Sl. No. allocation
    officer = body.dealing_officer_id or (a.id if a.has("mm.atr.edit") else None)
    check_officer(db, a, officer)
    check_project(db, a, body.project_id)
    if body.tender_mode not in tender_modes(db, a.org):
        raise HTTPException(422, "Choose an active mode of tender")
    if body.project_id:
        check_reference(db, a.org, body.project_id, body.at_no, procurement=True)
    live = fetch_linked(db, a, body)
    officer = body.dealing_officer_id or officer
    sl = (db.scalar(select(func.max(MmAtRecord.sl_no)).where(MmAtRecord.organization_id == a.org)) or 0) + 1
    r = MmAtRecord(organization_id=a.org, sl_no=sl, status="Active", created_by=a.id, updated_by=a.id, created_at=now(), updated_at=now(), version=1)
    for k in EDITABLE:
        setattr(r, k, None)
    st = local_stamp(db, a)
    for k in SUBJECTIVE:
        if not (live and k == "description"):  # a registered project's description is fetched as it is
            setattr(body, k, stamp_text(None, getattr(body, k), st))
    changes = apply(r, body)
    r.dealing_officer_id = officer
    log_dates(r, a, changes, body.extra_dates, now().isoformat())
    db.add(r)
    db.flush()
    history(db, a, r, "Created", changes)
    db.flush()
    audit(db, request, a.user, "mm.at_created", r, new={"sl_no": sl, "tender_no": r.tender_no})
    moved = activate_project(db, a, r)
    return ok(overlay(db, a, [row_json(r, a, user_names(db, a.org), a.today)])[0], f"A/T record Sl. No. {sl} added" + (f". {moved}" if moved else ""))


@router.put("/records/{rid}")
def update(rid: str, body: RecordIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    performance.lock(db, a.user)
    r = own_record(db, a, rid)
    if not a.can_edit(r):
        raise HTTPException(403, "You can update only active records assigned to you" if r.status == "Active" else "Archived records cannot be changed")
    if body.version is not None and body.version != r.version:
        raise HTTPException(409, "This record changed. Refresh before editing")
    officer = body.dealing_officer_id
    if officer != r.dealing_officer_id:
        if not (a.admin or (a.all and a.has("mm.atr.edit")) or r.created_by == a.id):
            raise HTTPException(403, "Only the Department Head, an administrator or the record's creator can reassign the Dealing Officer")
        check_officer(db, a, officer)
    check_project(db, a, body.project_id)
    if body.tender_mode != r.tender_mode and body.tender_mode not in tender_modes(db, a.org):
        raise HTTPException(422, "Choose an active mode of tender")
    if body.project_id and (body.project_id != r.project_id or body.at_no != r.at_no):
        check_reference(db, a.org, body.project_id, body.at_no, procurement=True)
    live = fetch_linked(db, a, body, rid)
    st = local_stamp(db, a)
    for k in SUBJECTIVE:
        if not (live and k == "description"):
            setattr(body, k, stamp_text(getattr(r, k), getattr(body, k), st))
    changes = apply(r, body)
    log_dates(r, a, changes, body.extra_dates, now().isoformat())
    if not changes:
        raise HTTPException(422, "No changes to save")
    r.updated_at, r.updated_by, r.version = now(), a.id, r.version + 1
    officer_for = a.acting_for(r)
    history(db, a, r, "Updated", changes, f"Updated on behalf of {user_names(db, a.org).get(officer_for)} (leave nomination)" if officer_for else "")
    db.flush()
    audit(db, request, a.user, "mm.at_updated", r, new={"sl_no": r.sl_no, "fields": sorted(changes)})
    moved = activate_project(db, a, r) if {"at_no", "at_date", "project_id", "schedule_count", "schedule_unit"} & set(changes) else None
    return ok(overlay(db, a, [row_json(r, a, user_names(db, a.org), a.today)])[0], f"Sl. No. {r.sl_no} saved" + (f". {moved}" if moved else ""))


class ArchiveIn(Input):
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/records/{rid}/archive")
def archive(rid: str, body: ArchiveIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.has("mm.atr.archive"):
        raise HTTPException(403, "Your role cannot archive records")
    r = own_record(db, a, rid)
    if r.status == "Archived":
        raise HTTPException(400, "Already archived")
    r.status, r.archive_reason, r.updated_at, r.updated_by, r.version = "Archived", body.reason.strip(), now(), a.id, r.version + 1
    history(db, a, r, "Archived", {"status": ["Active", "Archived"]}, body.reason.strip())
    db.flush()
    audit(db, request, a.user, "mm.at_archived", r, new={"sl_no": r.sl_no, "reason": body.reason.strip()})
    return ok(row_json(r, a, user_names(db, a.org), a.today), f"Sl. No. {r.sl_no} archived")


@router.post("/records/{rid}/restore")
def restore(rid: str, body: ArchiveIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.has("mm.atr.archive"):
        raise HTTPException(403, "Your role cannot restore records")
    r = own_record(db, a, rid)
    if r.status != "Archived":
        raise HTTPException(400, "The record is not archived")
    r.status, r.archive_reason, r.updated_at, r.updated_by, r.version = "Active", None, now(), a.id, r.version + 1
    history(db, a, r, "Restored", {"status": ["Archived", "Active"]}, body.reason.strip())
    db.flush()
    audit(db, request, a.user, "mm.at_restored", r, new={"sl_no": r.sl_no, "reason": body.reason.strip()})
    return ok(row_json(r, a, user_names(db, a.org), a.today), f"Sl. No. {r.sl_no} restored")


# ------------------------------------------------------------------ dashboard
@router.get("/dashboard")
def dashboard(scope: Literal["mine", "department"] = "mine", fl: Filters = Depends(), a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Totals, status mix, department / mode summaries, monthly A/T trend. "department" gives
    consolidated figures of all records (peers included); row lists stay limited to the user's own."""
    kw = {**fl.kw, "archived": False}
    rows = filtered(db, a, scope=scope, **kw)
    own = rows if scope == "mine" or a.all else filtered(db, a, scope="mine", **kw)
    issued = [r for r in rows if r.at_no and r.at_date]
    f = lambda v: float(v or 0)  # noqa: E731
    by = lambda key: sorted([{"key": k or "—", "count": len(v), "estimate": round(sum(f(x.estimate_net) for x in v), 2),
                              "order_gross": round(sum(f(x.order_gross) for x in v if x.at_no), 2), "issued": sum(1 for x in v if x.at_no and x.at_date)}
                             for k, v in _group(rows, key).items()], key=lambda x: -x["count"])
    months: dict[str, dict] = {}
    for r in issued:
        m = r.at_date.strftime("%Y-%m")
        x = months.setdefault(m, {"month": m, "count": 0, "order_gross": 0.0})
        x["count"] += 1
        x["order_gross"] = round(x["order_gross"] + f(r.order_gross), 2)
    names = user_names(db, a.org)
    return ok({
        "scope": scope, "records": len(rows),
        "totals": {"at_issued": len(issued), "order_gross": round(sum(f(r.order_gross) for r in issued), 2),
                   "savings_estimate": round(sum(f(r.estimate_net) - f(r.order_net) for r in issued if r.order_net is not None), 2),
                   "negotiation_savings": round(sum(f(r.negotiation_savings) for r in rows if r.negotiation == "Yes"), 2)},
        "status": [{"status": s, "count": sum(1 for r in rows if tender_status(r) == s)} for s in STATUSES],
        "byDepartment": by("indenting_department"), "byMode": by("tender_mode"),
        "monthly": [months[k] for k in sorted(months)],
        "pending": [row_json(r, a, names, a.today) for r in own if not (r.at_no and r.at_date)][:50],
        "overdue": [row_json(r, a, names, a.today) for r in own if r.delivery_date and r.delivery_date < a.today][:50],
    })


def _group(rows, key):
    out: dict = {}
    for r in rows:
        out.setdefault(getattr(r, key), []).append(r)
    return out


# ------------------------------------------------------------------ export
def cell(r: dict, key: str):
    if key == "last_change":
        v = r.get("last_change")
        return (datetime.fromisoformat(v).astimezone().strftime("%d-%m-%Y %H:%M") + (f" · {r.get('last_change_by')}" if r.get("last_change_by") else "")) if v else ""
    if key in DATE_FIELDS and (r.get("date_log") or {}).get(key):
        cur = datetime.fromisoformat(r[key]).strftime("%d-%m-%Y") if r.get(key) else ""
        more = "; ".join(f"{datetime.fromisoformat(x['date']).strftime('%d-%m-%Y')}{' (' + x['note'] + ')' if x.get('note') else ''}" for x in r["date_log"][key])
        return f"{cur} [also: {more}]"
    if key == "integrity_pact":
        v = r.get("integrity_pact") or ""
        return f"{v} / {r['ip_bidders']}" if r.get("ip_bidders") is not None else v
    v = r.get(key)
    if key.endswith("_date") and v:
        return datetime.fromisoformat(v).strftime("%d-%m-%Y")
    return v if v is not None else ""


@router.get("/export")
def export(request: Request, format: Literal["xlsx", "pdf"] = "xlsx", fl: Filters = Depends(), a: MmAccess = Depends(mm_access),
           db=Depends(get_db, scope="function")):
    if fl.kw["archived"] and not a.has("mm.atr.archive"):
        raise HTTPException(403, "Only users who can archive records can export the archive")
    names = user_names(db, a.org)
    rows = overlay(db, a, [row_json(r, a, names, a.today) for r in filtered(db, a, **fl.kw)])
    heads = [l for _, l in COLUMNS] + ["Savings against Estimate (₹)", "Tender Status", "Dealing Officer", "Project", "Approved Schedule"]
    data = [[cell(r, k) for k, _ in COLUMNS] + [r["savings_estimate"] if r["savings_estimate"] is not None else "", r["tender_status"], r["dealing_officer"] or "",
                                                r["project"] or "", f"{r['schedule_count']} {r['schedule_unit']}(s)" if r["schedule_count"] else ""]
            for r in rows]
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    audit(db, request, a.user, "mm.at_exported", db.get(Organization, a.org), new={"format": format, "rows": len(rows)})
    if format == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = "A-T Register"
        ws.append(heads)
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F2A4A")
            c.alignment = Alignment(wrap_text=True, vertical="center")
        money = {i for i, (k, _) in enumerate(COLUMNS) if k in ("estimate_net", "estimate_gross", "order_net", "order_gross", "negotiation_savings")} | {len(COLUMNS)}
        for row, src in zip(data, rows):
            ws.append(row)
            if src["at_pending"]:
                for c in ws[ws.max_row]:
                    c.fill = PatternFill("solid", fgColor="FFF3DC")
        for col in money:
            for c in ws.iter_cols(min_col=col + 1, max_col=col + 1, min_row=2):
                for x in c:
                    x.number_format = '"₹" #,##,##0.00'
        for i, h in enumerate(heads, start=1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = 14 if i > 1 else 7
        ws.freeze_panes = "B2"
        buf = io.BytesIO()
        wb.save(buf)
        return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="AT_Register_{stamp}.xlsx"'})
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A3), leftMargin=18, rightMargin=18, topMargin=24, bottomMargin=24,
                            title="Online A/T Register")
    small = ParagraphStyle("s", fontSize=5.6, leading=6.8)
    head = ParagraphStyle("h", fontSize=5.6, leading=6.8, textColor=colors.white, fontName="Helvetica-Bold")
    rupee = lambda v: f"Rs {v:,.2f}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)  # noqa: E731
    money_idx = {i for i, (k, _) in enumerate(COLUMNS) if k in ("estimate_net", "estimate_gross", "order_net", "order_gross", "negotiation_savings")} | {len(COLUMNS)}
    table = [[Paragraph(h.replace("₹", "Rs"), head) for h in heads]]
    for row in data:
        table.append([Paragraph(rupee(v) if i in money_idx and v != "" else str(v), small) for i, v in enumerate(row)])
    t = Table(table, repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2A4A")), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#B8C4D1")),
             ("VALIGN", (0, 0), (-1, -1), "TOP")]
    for i, src in enumerate(rows, start=1):
        if src["at_pending"]:
            style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#FFF3DC")))
    t.setStyle(TableStyle(style))
    org = db.get(Organization, a.org)
    doc.build([Paragraph(f"Online A/T Register — {org.name}", getSampleStyleSheet()["Title"]),
               Paragraph(f"{len(rows)} record(s) · generated {datetime.now():%d-%m-%Y %H:%M} by {a.name} · highlighted rows: A/T pending",
                         getSampleStyleSheet()["Normal"]), Spacer(1, 8), t])
    return Response(buf.getvalue(), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="AT_Register_{stamp}.pdf"'})


# ------------------------------------------------------------------ Project Approval & Contract Data (2026-11-19)
# Authorised Project MM users enter, per project: PR No., PO No., Stage-II approval date and approved cost,
# LOA date and contract effective date. A project is released to Project Monitoring (its dropdowns, S-Curve,
# DPR, Safety, PPM) only when the four Stage-II / LOA / contract details are saved. Once a value is saved,
# only Admin may change it. Every change is audited and written to the project's stage history.
def can_enter_approvals(a: MmAccess) -> bool:
    return a.admin or a.has("mm.approval.edit") or a.has("mm.atr.edit")


def approval_row(db, p, pm, values, a: MmAccess, docs: dict | None = None, stages: bool = False) -> dict:
    """stages=True adds the stage-wise approval processes (same data as Project Stage Management)."""
    from app.api.v1.monitoring import gate_values, display_no, contract_signed, monitor_missing, gross_cost_cr, settings_of, approval_stages, CRORE, project_amr_category
    from app.services import monitoring_rules as R
    g = gate_values(p, values)
    missing = monitor_missing(db, p, pm, values)
    gross, gross_src = gross_cost_cr(p, values)
    threshold = float(settings_of(db, a.org).amr_threshold)
    can_edit = can_enter_approvals(a) and not pm.dropped
    extra = {}
    if stages:
        extra = {"approvalStages": approval_stages(db, a.org, pm, values, [R.FORMULATION, R.STAGE1, R.TENDERING, R.STAGE2] if can_edit else []),
                 "id": p.id, "stageNo": pm.stage, "route": pm.route, "routeName": R.ROUTES.get(pm.route, pm.route)}
    return {**extra, "project_id": p.id, "reg_no": pm.project_no, "name": p.name, "pr_no": pm.pr_no, "po_no": pm.po_no,
            "contract_type": p.contract_type, "base_cost": float(p.base_value / CRORE) if p.base_value is not None else None,
            "net_itc": float(p.input_tax / CRORE) if p.input_tax is not None else None,
            "gross_cost": round(gross, 4), "gross_source": gross_src, "threshold": threshold,
            "amr": project_amr_category(p, pm, values, threshold), "monitor_selected": bool(pm.monitor_selected),
            "display_no": display_no(p, pm), "contract_signed": contract_signed(p),
            "stage": "Project Dropped" if pm.dropped else R.STAGES[pm.stage],
            "stage2_date": g["stage2_date"].isoformat() if g["stage2_date"] else None, "stage2_cost": g["stage2_cost"],
            "loa_date": p.loa_date.isoformat() if p.loa_date else None, "effective_date": p.start_date.isoformat() if p.start_date else None,
            "finish": p.planned_completion_date.isoformat() if p.planned_completion_date else None,
            "schedule_count": p.schedule_count, "schedule_unit": p.schedule_unit,
            "missing": missing, "released": not missing and not pm.dropped,
            "admin_released": bool(pm.admin_released), "released_by": pm.released_by, "release_note": pm.release_note,
            "documents": docs or {"loa": [], "effective": []},
            "can_edit": can_edit, "admin": a.admin, "version": p.version}


@router.get("/project-approvals")
def project_approvals(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    from app.models import PmProject, Project
    from app.api.v1.monitoring import materialize, approval_map
    materialize(db, a.org, a.today)
    rows = db.execute(select(Project, PmProject).join(PmProject, PmProject.project_id == Project.id)
                      .where(Project.organization_id == a.org, Project.is_active.is_(True)).order_by(PmProject.project_no)).all()
    vals = approval_map(db, [p.id for p, _ in rows])
    docs = project_docs(db, [p.id for p, _ in rows])
    return ok({"rows": [approval_row(db, p, m, vals.get(p.id, {}), a, docs.get(p.id)) for p, m in rows], "canEdit": can_enter_approvals(a), "admin": a.admin})


@router.get("/project-approvals/{pid}")
def project_approval(pid: str, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """One project with its stage-wise approval processes (the Approval & Contract Data dialog)."""
    return ok(_approval_one(db, a, pid))


def _approval_one(db, a: MmAccess, pid: str) -> dict:
    from app.models import PmProject, Project
    from app.api.v1.monitoring import approval_map
    p, pm = db.get(Project, pid), db.get(PmProject, pid)
    if not p or not pm or p.organization_id != a.org or not p.is_active:
        raise HTTPException(404, "Project not found")
    return approval_row(db, p, pm, approval_map(db, [pid]).get(pid, {}), a, project_docs(db, [pid]).get(pid), stages=True)


class StageValuesIn(Input):
    values: list[dict] = Field(max_length=200)


@router.put("/project-approvals/{pid}/stages")
def save_project_stage_values(pid: str, body: StageValuesIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Stage-wise approval processes entered from Approval & Contract Data: the same records as Project Stage
    Management, so a value saved on either page shows on both (2026-11-20)."""
    from app.models import PmProject, Project
    from app.api.v1.monitoring import ApprovalValueIn, steps_by_stage, write_approval_values, approval_map
    if not can_enter_approvals(a):
        raise HTTPException(403, "Your role cannot enter project approval details")
    performance.lock(db, a.user)
    p, pm = db.get(Project, pid), db.get(PmProject, pid)
    if not p or not pm or p.organization_id != a.org or not p.is_active:
        raise HTTPException(404, "Project not found")
    if pm.dropped:
        raise HTTPException(400, "This project has been dropped")
    items = [ApprovalValueIn(**v) for v in body.values]
    steps = {s.key: s for st in steps_by_stage(db, a.org, True).values() for s in st}
    before = {k: (v.on_date, v.gross, v.net_itc) for k, v in approval_map(db, [pid]).get(pid, {}).items()}
    changed = write_approval_values(db, pid, steps, items, a.today, a.name)
    if changed:
        audit(db, request, a.user, "mm.project_stage_values_saved", p, old={k: [str(x) for x in v] for k, v in before.items()},
              new={"project_no": pm.project_no, "fields": changed})
    return ok(_approval_one(db, a, pid), "Approval processes saved" if changed else "No changes")


class ApprovalDataIn(Input):
    """Only the fields sent are changed (the Stage-II values may also come from the stage table)."""
    contract_type: Literal["EPC", "COM", "BOM", "BOO"] | None = None
    amr_category: Literal["Plant Level AMR", "Corporate AMR"] | None = None
    pr_no: str | None = Field(default=None, max_length=60)
    po_no: str | None = Field(default=None, max_length=60)
    stage2_date: date | None = None
    stage2_cost: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=4)  # ₹ crore
    loa_date: date | None = None
    effective_date: date | None = None
    schedule_count: int | None = Field(default=None, ge=1, le=1200)
    schedule_unit: Literal["Month", "Week"] | None = None
    # Gross cost = Base cost + Net of ITC (₹ crore; stored on the project like Project Master's Base Value / ITC).
    base_cost: Decimal | None = Field(default=None, ge=0, max_digits=23, decimal_places=9)
    net_itc: Decimal | None = Field(default=None, ge=0, max_digits=23, decimal_places=9)
    remark: str = Field(default="", max_length=1000)
    version: int | None = None


@router.put("/project-approvals/{pid}")
def save_project_approval(pid: str, body: ApprovalDataIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    from app.models import PmApprovalValue, PmHistory, PmProgressLog, PmProject, Project
    from app.api.v1.monitoring import (materialize, approval_map, gate_values, FIELD_LABELS, sync_project, cost_cr, CRORE,
                                       monitor_missing, gross_cost_cr, settings_of)
    from app.api.v1.project_contract import completion
    from app.services import monitoring_rules as R
    from app.services.monitoring_capex import seed_project_capex
    if not can_enter_approvals(a):
        raise HTTPException(403, "Your role cannot enter project approval and contract details")
    performance.lock(db, a.user)
    materialize(db, a.org, a.today)
    p = db.get(Project, pid)
    pm = db.get(PmProject, pid)
    if not p or not pm or p.organization_id != a.org or not p.is_active:
        raise HTTPException(404, "Project not found")
    if pm.dropped:
        raise HTTPException(400, "This project has been dropped")
    if body.version is not None and body.version != p.version:
        raise HTTPException(409, "This project changed meanwhile. Refresh and try again")
    values = approval_map(db, [pid]).get(pid, {})
    g = gate_values(p, values)
    crore = lambda v: float(v / CRORE) if v is not None else None  # noqa: E731
    old = {"contract_type": p.contract_type, "amr_category": ("Corporate AMR" if pm.route in ("corporate", "board") else "Plant Level AMR"), "pr_no": pm.pr_no, "po_no": pm.po_no, "stage2_date": g["stage2_date"], "stage2_cost": g["stage2_cost"],
           "loa_date": p.loa_date, "effective_date": p.start_date, "schedule_count": p.schedule_count, "schedule_unit": p.schedule_unit,
           "base_cost": crore(p.base_value), "net_itc": crore(p.input_tax)}
    sent = body.model_fields_set  # fields left out keep their saved value
    new = {k: (getattr(body, k) if k in sent else old[k]) for k in old}
    if "pr_no" in sent:
        new["pr_no"] = (body.pr_no or "").strip() or None
    if "po_no" in sent:
        new["po_no"] = (body.po_no or "").strip() or None
    for k in ("stage2_cost", "base_cost", "net_itc"):
        if k in sent:
            new[k] = float(getattr(body, k)) if getattr(body, k) is not None else None
    norm = lambda v: v.isoformat() if hasattr(v, "isoformat") else (round(v, 9) if isinstance(v, float) else v)  # noqa: E731
    changes = {k: [norm(old[k]), norm(new[k])] for k in old if norm(old[k]) != norm(new[k])}
    if not changes:
        return ok(_approval_one(db, a, pid), "No changes")
    if not a.admin and (new["base_cost"] is None) != (new["net_itc"] is None):
        raise HTTPException(422, "Enter both Base cost and Net of ITC (0 if none)")
    if new["contract_type"] == "EPC" and (new["base_cost"] is None or new["net_itc"] is None) and ("contract_type" in changes or (not a.admin and "effective_date" in changes and new["effective_date"])):
        raise HTTPException(422, "EPC projects require both Base cost and Net of ITC (enter 0 if none)")
    if "amr_category" in changes and new["contract_type"] not in ("COM", "BOM", "BOO"):
        raise HTTPException(422, "Select the AMR category for COM, BOM or BOO projects")
    # Saved details are changed by Admin only; authorised MM users fill in what is still empty.
    locked = [k for k in changes if k != "amr_category" and old[k] not in (None, "") and not a.admin]
    if locked:
        labels = FIELD_LABELS | {"contract_type": "Project type", "pr_no": "PR No.", "po_no": "PO No.", "schedule_count": "Schedule", "schedule_unit": "Schedule"}
        raise HTTPException(403, "Only Admin can change saved details: " + ", ".join(sorted({labels[k] for k in locked})))
    # Entering the LOA date or the contract effective date needs its document (2026-11-19).
    have = project_docs(db, [pid]).get(pid, {})
    for key, kind, label in (("loa_date", "loa", "LOA document"), ("effective_date", "effective", "contract / effective-date document")):
        if not a.admin and key in changes and new[key] is not None and not have.get(kind):
            raise HTTPException(422, f"Upload the {label} before saving the {'LOA date' if kind == 'loa' else 'contract effective date'}")
    for d, label in ((new["stage2_date"], "Stage-II approval date"), (new["loa_date"], "LOA date")):
        if d and d > a.today:
            raise HTTPException(422, f"{label} cannot be in the future")
    if new["loa_date"] and new["effective_date"] and new["loa_date"] > new["effective_date"]:
        raise HTTPException(422, "LOA date cannot be after the contract effective date")
    if not a.admin and bool(new["schedule_count"]) != bool(new["schedule_unit"]):
        raise HTTPException(422, "Enter the contract schedule as a number together with Months or Weeks")
    # Stage-II values live in the approval processes of the Stage-2 window (same data as Stage Management).
    for key, on, gross in (("stage2_approval", new["stage2_date"], None), ("stage2_cost", None, new["stage2_cost"])):
        if ("stage2_date" if key == "stage2_approval" else "stage2_cost") not in changes:
            continue
        row = db.get(PmApprovalValue, (pid, key))
        if key == "stage2_cost":  # final freeze (Project MM revised structure)
            from app.api.v1.mm_chain import guard_frozen
            guard_frozen(db, pid, (Decimal(str(gross)) * CRORE).quantize(Decimal("0.01")) if gross is not None else None)
        if on is None and gross is None:
            if row:
                db.delete(row)
            continue
        if not row:
            row = PmApprovalValue(project_id=pid, step_key=key, remark="")
            db.add(row)
        row.on_date, row.gross = on, (Decimal(str(gross)) if gross is not None else None)
        if key == "stage2_cost":
            row.amount_rs = (row.gross * CRORE).quantize(Decimal("0.01")) if row.gross is not None else None
        row.updated_by = a.name
    if "pr_no" in changes:
        from app.models import MmProject
        check_reference(db, a.org, pid, new["pr_no"])
        registration = db.get(MmProject, pid)
        if registration:
            if not new["pr_no"]:
                raise HTTPException(422, "A registered project requires an Indent / PR number")
            registration.indent_no = new["pr_no"]
            registration.version += 1
    if "po_no" in changes:
        check_reference(db, a.org, pid, new["po_no"], procurement=True)
    pm.pr_no, pm.po_no = new["pr_no"], new["po_no"]
    p.contract_type = new["contract_type"]
    if p.contract_type in ("COM", "BOM", "BOO") and "amr_category" in changes:
        pm.route = "corporate" if new["amr_category"] == "Corporate AMR" else "plant"
    if "base_cost" in changes or "net_itc" in changes:
        # Same fields as Project Master (Base Value, Input Tax Credit); gross cost = their sum.
        to_rs = lambda v: (Decimal(str(v)) * CRORE).quantize(Decimal("0.01")) if v is not None else None  # noqa: E731
        p.base_value, p.input_tax = to_rs(new["base_cost"]), to_rs(new["net_itc"])
        if p.base_value is not None and p.input_tax is not None:
            p.project_value = p.base_value + p.input_tax
    p.loa_date = new["loa_date"]
    p.schedule_count, p.schedule_unit = new["schedule_count"], new["schedule_unit"]
    p.start_date = new["effective_date"]
    if p.start_date and p.schedule_count and p.schedule_unit:
        p.planned_completion_date = completion(p.start_date, p.schedule_count, p.schedule_unit)
    elif p.start_date and p.planned_completion_date and p.planned_completion_date < p.start_date:
        raise HTTPException(422, "The scheduled completion is before the new effective date: enter the contract schedule (months / weeks)")
    p.updated_by = a.id
    db.flush()
    values = approval_map(db, [pid]).get(pid, {})
    # 2026-11-20: the contract effective date starts the contract (Ongoing). The gross cost sets the AMR route:
    # 30 Cr or more → Corporate AMR, monitored at once; below 30 Cr → Plant Level AMR, monitored when Admin selects it.
    threshold = float(settings_of(db, a.org).amr_threshold)
    gross = gross_cost_cr(p, values)[0]
    if p.contract_type not in ("COM", "BOM", "BOO") and ("base_cost" in changes or "net_itc" in changes or "effective_date" in changes or "contract_type" in changes):
        pm.route = R.default_route(gross, threshold)
    missing_now = monitor_missing(db, p, pm, values)
    released = not missing_now
    note = ""
    if p.start_date and pm.stage < R.ONGOING:
        prev = R.STAGES[pm.stage]
        pm.stage = R.ONGOING
        action = ("Contract effective date saved – released to Project Monitoring" if released
                  else "Contract effective date saved – awaiting Project Monitoring requirements")
        db.add(PmHistory(organization_id=a.org, project_id=pid, on_date=a.today, from_stage=prev, to_stage=R.STAGES[R.ONGOING],
                         action=action, by_name=a.name, remark=body.remark.strip()))
        if not db.scalar(select(PmProgressLog.id).where(PmProgressLog.project_id == pid).limit(1)):
            db.add(PmProgressLog(project_id=pid, on_date=a.today, pct=Decimal(0)))
        note = " · released to Project Monitoring (Ongoing)" if released else \
            " · Ongoing; awaiting Project Monitoring requirements"
    else:
        db.add(PmHistory(organization_id=a.org, project_id=pid, on_date=a.today, from_stage=R.STAGES[pm.stage], to_stage=R.STAGES[pm.stage],
                         action="Approval / contract details updated (Project MM)", by_name=a.name,
                         remark="; ".join(f"{k}: {v[0] or '—'} → {v[1] or '—'}" for k, v in changes.items())[:1000]))
    sync_project(db, p, pm, a.today)
    db.flush()
    from app.api.v1.mm_chain import freeze_if_due
    freeze_if_due(db, pid, a.name)
    if p.start_date and p.planned_completion_date:
        seed_project_capex(db, pid, cost_cr(p), p.start_date, p.planned_completion_date)
    audit(db, request, a.user, "mm.project_approval_saved", p, old={k: v[0] for k, v in changes.items()},
          new={**{k: v[1] for k, v in changes.items()}, "project_no": pm.project_no, "released": released})
    return ok(_approval_one(db, a, pid), "Details saved" + note)



# ------------------------------------------------------------------ LOA / contract documents (2026-11-19)
DOC_KINDS = {"completion": "Completion certificate", "loa": "LOA document", "effective": "Contract / effective-date document"}


def project_docs(db, ids) -> dict:
    from app.models import PmProjectDocument
    out: dict = {}
    if not ids:
        return out
    for d in db.scalars(select(PmProjectDocument).where(PmProjectDocument.project_id.in_(ids), PmProjectDocument.deleted_at.is_(None))
                        .order_by(PmProjectDocument.created_at)):
        out.setdefault(d.project_id, {"loa": [], "effective": [], "completion": []})[d.kind].append(
            {"id": d.id, "file_name": d.file_name, "size": d.size, "by": d.uploaded_by_name, "at": d.created_at.isoformat() if d.created_at else None,
             "media_type": d.media_type})
    return out


@router.post("/project-approvals/{pid}/documents", status_code=201)
async def upload_project_document(pid: str, request: Request, kind: Literal["loa", "effective"] = Query(),
                                  filename: str = Query(min_length=1, max_length=240), a: MmAccess = Depends(mm_access),
                                  db=Depends(get_db, scope="function")):
    from pathlib import PurePath
    from app.models import PmProjectDocument, Project
    from app.services import evidence_rules, evidence_files, storage
    if not can_enter_approvals(a):
        raise HTTPException(403, "Your role cannot upload approval / contract documents")
    p = db.get(Project, pid)
    if not p or p.organization_id != a.org or not p.is_active:
        raise HTTPException(404, "Project not found")
    return await store_project_document(db, request, p, a.user, kind, filename)


async def store_project_document(db, request, p, user, kind, filename):
    from pathlib import PurePath
    from app.models import PmProjectDocument
    from app.services import evidence_rules, evidence_files, storage
    org, pid = p.organization_id, p.id
    filename = PurePath(filename.replace("\\", "/")).name
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    rules = evidence_rules.for_upload(db, org, extension, "pms")
    upload = await evidence_files.Upload().receive(request.stream(), None)
    try:
        if not upload.size:
            raise HTTPException(422, "File is empty")
        if not evidence_files.detected_ok(extension, upload.head):
            raise HTTPException(422, "The file's content does not match its type (." + extension + "). Upload the original file.")
        storage.check_upload(db, org, upload.size)
        scan_status = evidence_files.scan(upload.path)
        if scan_status == "infected":
            raise HTTPException(422, "This file failed the security (malware) scan and was not uploaded.")
        doc = PmProjectDocument(organization_id=org, project_id=pid, kind=kind, file_name=filename, media_type=rules["mime"],
                                size=upload.size, stored_bytes=upload.size, sha256=upload.sha.hexdigest(), scan_status=scan_status,
                                uploaded_by=user.id, uploaded_by_name=user.full_name, created_at=now())
        db.add(doc)
        db.flush()
        doc.storage_path = upload.keep(org, doc.id)
        db.flush()
    finally:
        upload.discard()
    audit(db, request, user, "mm.project_document_uploaded", p, new={"kind": DOC_KINDS[kind], "file_name": filename, "size": doc.size})
    return ok(project_docs(db, [pid]).get(pid), f"{DOC_KINDS[kind]} uploaded")


def _project_doc(db, a: MmAccess, key):
    from app.models import PmProjectDocument
    d = db.get(PmProjectDocument, key)
    if not d or d.organization_id != a.org or d.deleted_at or d.kind == "completion":
        raise HTTPException(404, "Document not found")
    return d


@router.get("/project-documents/{key}/download")
def download_project_document(key: str, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    from app.services import evidence_files
    return evidence_files.response(_project_doc(db, a, key))


@router.get("/project-documents/{key}/preview")
def preview_project_document(key: str, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    from app.services import evidence_files
    d = _project_doc(db, a, key)
    if d.media_type not in evidence_files.PREVIEWABLE:
        raise HTTPException(415, "This file type cannot be previewed. Download it instead.")
    return evidence_files.response(d, inline=True)


@router.post("/project-documents/{key}/remove")
def remove_project_document(key: str, body: ArchiveIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Admin only: mark a wrongly uploaded document as removed (the entry and the audit trail are kept)."""
    if not a.admin:
        raise HTTPException(403, "Only Admin can remove an uploaded document")
    d = _project_doc(db, a, key)
    d.deleted_at, d.deleted_by = now(), a.id
    db.flush()
    audit(db, request, a.user, "mm.project_document_removed", d, old={"file_name": d.file_name}, new={"reason": body.reason.strip()})
    return ok({"id": d.id}, "Document removed")


# ------------------------------------------------------------------ leave nominations (2026-11-19)
class DelegationIn(Input):
    delegate_id: str
    from_date: date
    to_date: date | None = None
    reason: str = Field(default="", max_length=1000)
    officer_id: str | None = None  # Admin may record a nomination for an officer


class RevokeIn(Input):
    reason: str = Field(default="", max_length=1000)


def delegation_json(d: MmDelegation, names: dict, today: date) -> dict:
    live = d.is_active and d.from_date <= today and (d.to_date is None or d.to_date >= today)
    return {"id": d.id, "officer_id": d.officer_id, "officer": names.get(d.officer_id), "delegate_id": d.delegate_id,
            "delegate": names.get(d.delegate_id), "from_date": d.from_date.isoformat(), "to_date": d.to_date.isoformat() if d.to_date else None,
            "reason": d.reason, "is_active": d.is_active, "in_effect": live,
            "status": "Withdrawn" if not d.is_active else "In effect" if live else "Scheduled" if d.from_date > today else "Ended",
            "created_at": d.created_at.isoformat() if d.created_at else None, "created_by": names.get(d.created_by),
            "revoked_at": d.revoked_at.isoformat() if d.revoked_at else None, "revoked_by": names.get(d.revoked_by), "revoke_reason": d.revoke_reason}


@router.get("/delegations")
def delegations(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    names = user_names(db, a.org)
    q = select(MmDelegation).where(MmDelegation.organization_id == a.org)
    if not a.admin:
        q = q.where(or_(MmDelegation.officer_id == a.id, MmDelegation.delegate_id == a.id))
    rows = [delegation_json(d, names, a.today) for d in db.scalars(q.order_by(MmDelegation.created_at.desc()))]
    users = [{"id": u.id, "name": u.full_name} for u in db.scalars(select(User).where(
        User.organization_id == a.org, User.is_active.is_(True), User.is_super_admin.is_(False), User.id != a.id).order_by(User.full_name))]
    return ok({"given": [r for r in rows if r["officer_id"] == a.id], "received": [r for r in rows if r["delegate_id"] == a.id],
               "all": rows if a.admin else [], "users": users, "canNominate": a.admin or a.has("mm.atr.edit"), "admin": a.admin})


@router.post("/delegations", status_code=201)
def nominate(body: DelegationIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    officer = body.officer_id if (a.admin and body.officer_id) else a.id
    if officer == a.id and not a.has("mm.atr.edit"):
        raise HTTPException(403, "Only a Dealing Officer (A/T Register edit right) can nominate someone")
    if body.delegate_id == officer:
        raise HTTPException(422, "Choose someone other than the Dealing Officer")
    if body.to_date and body.to_date < body.from_date:
        raise HTTPException(422, "'To' date cannot be before 'From' date")
    if body.from_date < a.today and not a.admin:
        raise HTTPException(422, "The nomination cannot start in the past")
    for uid in (officer, body.delegate_id):
        u = db.get(User, uid)
        if not u or u.organization_id != a.org or not u.is_active:
            raise HTTPException(422, "Choose an active user")
    d = MmDelegation(organization_id=a.org, officer_id=officer, delegate_id=body.delegate_id, from_date=body.from_date, to_date=body.to_date,
                     reason=body.reason.strip(), is_active=True, created_at=now(), created_by=a.id)
    db.add(d)
    db.flush()
    names = user_names(db, a.org)
    audit(db, request, a.user, "mm.delegation_created", d, new={"officer": names.get(officer), "delegate": names.get(body.delegate_id),
                                                                "from": body.from_date.isoformat(), "to": body.to_date.isoformat() if body.to_date else None})
    return ok(delegation_json(d, names, a.today), f"{names.get(body.delegate_id)} can update {'your' if officer == a.id else names.get(officer) + chr(39) + 's'} A/T records from {body.from_date:%d-%m-%Y}"
              + (f" to {body.to_date:%d-%m-%Y}" if body.to_date else " until withdrawn"))


@router.post("/delegations/{key}/revoke")
def revoke_nomination(key: str, body: RevokeIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    d = db.get(MmDelegation, key)
    if not d or d.organization_id != a.org:
        raise HTTPException(404, "Nomination not found")
    if not (a.admin or d.officer_id == a.id):
        raise HTTPException(403, "Only the Dealing Officer who nominated (or Admin) can withdraw it")
    if not d.is_active:
        raise HTTPException(400, "Already withdrawn")
    d.is_active, d.revoked_at, d.revoked_by, d.revoke_reason = False, now(), a.id, body.reason.strip() or None
    db.flush()
    audit(db, request, a.user, "mm.delegation_revoked", d, new={"reason": body.reason.strip()})
    names = user_names(db, a.org)
    return ok(delegation_json(d, names, a.today),
              f"Nomination withdrawn: {names.get(d.delegate_id)} can no longer update {'your' if d.officer_id == a.id else names.get(d.officer_id) + chr(39) + 's'} A/T records")
