"""Project MM — revised hierarchical structure (2026-11-28).

1. Project Registration   (mm_projects + the shared Project List row + its Project Monitoring record)
2. Project Stage Management (the 38 Stage Master items; values in pm_approval_values, shared with Project Monitoring)
3. Online A/T Register    (mm_at_records; project details, estimates and tender dates are fetched from 1 and 2)
4. Indent Summary          (view only)
5. Timeline and MIS        (view only)

Single-entry rule: master data only in Registration, milestone dates / stage costs only in Stage Management,
tender commercial / contractor / A/T details only in the A/T Register. Everything else is fetched.

Dynamic Estimate (net of ITC) = the latest available of Basic Estimate → Formulation Amount (item 3) →
Stage-I Cost (15) → Firmed-up Cost (34) → Stage-II Cost (38). Entering the Stage-II Cost freezes the estimate
(final approved estimate); after that it changes only through an approved revision (reason + audit trail).
Dynamic Gross Estimate = Dynamic Estimate + GST at the GST Master rate of the project's GST category."""
from __future__ import annotations

import io
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field, field_validator
from sqlalchemy import select, func
from app.services.department_directory import department_choices
from app.api.v1.auth import ok
from app.api.v1.mm import MmAccess, mm_access, officers, SANCTION_TYPES, user_names, tender_modes, check_reference
from app.db.session import get_db
from app.models import (
    Employee, MmAtRecord, MmChainHistory, MmEstimateRevision, MmGstRate, MmProject, MmVendor, Organization,
    OrganizationNode, PmApprovalValue, PmHistory, PmProject, Project, ProjectStatus,
)
from app.schemas.foundation import Input
from app.services import performance
from app.services import monitoring_rules as R
from app.services.audit import record as audit

router = APIRouter(prefix="/mm/chain", tags=["Project MM – revised structure"])
CRORE = Decimal(10_000_000)
PROJECT_TYPES = ["Plant AMR", "Corporate AMR"]
ROUTE_OF_TYPE = {"Plant AMR": "plant", "Corporate AMR": "corporate"}
DEFAULT_GST = ("Standard", Decimal("18.00"))
# Cost hierarchy of the Dynamic Estimate: (step key, label, source). The first is the registration value.
LADDER = [("basic_estimate", "Basic Estimate", "Project Registration"),
          ("formulation_amount", "Formulation Amount", "Formulation Stage · Item 3"),
          ("stage1_cost", "Stage-I Cost", "Stage-I Clearance · Item 15"),
          ("firming_up_cost", "Firmed-up Cost", "Tendering · Item 34"),
          ("stage2_cost", "Stage-II Cost", "Stage-II Approval · Item 38")]
STAGES = [(R.FORMULATION, "formulation", "Formulation Stage"), (R.STAGE1, "stage1", "Stage-I Clearance"),
          (R.TENDERING, "tendering", "Tendering"), (R.STAGE2, "stage2", "Stage-II Approval")]
# Tender dates fetched from Stage Management (Tendering items 19, 20, 29 / 30).
NIT_KEY, OPENING_KEY, RA_KEYS = "uploading_nit", "opening_offers", ("reverse_auction_revised_price", "ra_report_l1_breakup")
now = lambda: datetime.now(timezone.utc)  # noqa: E731
F = lambda v: float(v) if v is not None else None  # noqa: E731
iso = lambda d: d.isoformat() if d else None  # noqa: E731
TWO = Decimal("0.01")


# ------------------------------------------------------------------ rights
def _pm_codes(a: MmAccess) -> set[str]:
    return {p.permission.code for g in a.user.grants for p in g.role.permissions if p.permission.code.startswith("pm.")}


def can_register(a: MmAccess) -> bool:
    return a.admin or a.has("mm.atr.create") or "pm.projects.create" in _pm_codes(a)


def can_stage(a: MmAccess) -> bool:
    return a.admin or a.has("mm.approval.edit") or a.has("mm.atr.edit")


def can_authorise(a: MmAccess) -> bool:
    """Authorised revisions: frozen-estimate revisions and the GST Master."""
    return a.admin or a.has("mm.revision.approve")


def can_edit_project(a: MmAccess, mp: MmProject) -> bool:
    if a.admin or a.all:
        return True
    return mp.dealing_officer_id == a.id or mp.created_by == a.id or (mp.dealing_officer_id in a.delegated_from)


# ------------------------------------------------------------------ GST Master
def ensure_gst(db, org: str):
    if not db.scalar(select(MmGstRate.id).where(MmGstRate.organization_id == org).limit(1)):
        db.add(MmGstRate(organization_id=org, category=DEFAULT_GST[0], rate=DEFAULT_GST[1], effective_from=date(2017, 7, 1),
                         reason="Default rate (GST Master created)", is_active=True, created_at=now(), created_by="System"))
        db.flush()


def gst_rows(db, org: str) -> list[MmGstRate]:
    ensure_gst(db, org)
    return list(db.scalars(select(MmGstRate).where(MmGstRate.organization_id == org).order_by(MmGstRate.category, MmGstRate.effective_from, MmGstRate.created_at)))


def gst_rate(rows: list[MmGstRate], category: str, on: date) -> Decimal | None:
    best = None
    for g in rows:
        if g.is_active and g.category == category and g.effective_from <= on:
            if best is None or (g.effective_from, g.created_at) >= (best.effective_from, best.created_at):
                best = g
    return best.rate if best else None


def gst_categories(rows: list[MmGstRate], on: date) -> list[dict]:
    cats = sorted({g.category for g in rows if g.is_active})
    return [{"category": c, "rate": F(gst_rate(rows, c, on))} for c in cats]


def with_gst(net: Decimal | None, rate: Decimal | None) -> Decimal | None:
    if net is None:
        return None
    return (net * (1 + (rate or 0) / Decimal(100))).quantize(TWO, ROUND_HALF_UP)


# ------------------------------------------------------------------ stage values and the dynamic estimate
def stage_amount(v) -> Decimal | None:
    """Amount of an Amount item in ₹ (entered in Project MM in ₹; older entries in ₹ crore)."""
    if v is None:
        return None
    if v.amount_rs is not None:
        return v.amount_rs if v.amount_rs > 0 else None
    if v.gross is not None and v.gross > 0:
        return (Decimal(v.gross) * CRORE).quantize(TWO)
    return None


def value_map(db, ids) -> dict[str, dict[str, PmApprovalValue]]:
    out: dict = {}
    if ids:
        for v in db.scalars(select(PmApprovalValue).where(PmApprovalValue.project_id.in_(list(ids)))):
            out.setdefault(v.project_id, {})[v.step_key] = v
    return out


def estimate(mp: MmProject, values: dict, rows: list[MmGstRate], today: date) -> dict:
    ladder, current, source = [], mp.basic_estimate, "Basic Estimate"
    for key, label, src in LADDER:
        amt = mp.basic_estimate if key == "basic_estimate" else stage_amount(values.get(key))
        if amt is not None and key != "basic_estimate":
            current, source = amt, label
        ladder.append({"key": key, "label": label, "source": src, "amount": F(amt), "entered": amt is not None})
    frozen = mp.final_estimate is not None
    if frozen:
        current, source = mp.final_estimate, "Final approved estimate (Stage-II Cost)"
    rate = mp.final_gst_rate if frozen and mp.final_gst_rate is not None else gst_rate(rows, mp.gst_category, today)
    for step in ladder:
        step["current"] = step["label"] == source or (frozen and step["key"] == "stage2_cost")
    uses_itc = source == "Basic Estimate" and mp.estimate_itc is not None
    gross = current + mp.estimate_itc if uses_itc else with_gst(current, rate)
    return {"net": F(current), "gross": F(gross), "uses_itc": uses_itc, "source": source, "gst_rate": F(rate),
            "gst_category": mp.gst_category, "frozen": frozen, "final": F(mp.final_estimate),
            "frozen_at": iso(mp.frozen_at), "frozen_by": mp.frozen_by, "ladder": ladder,
            "initial_gross": F(mp.basic_estimate + mp.estimate_itc) if mp.estimate_itc is not None else F(with_gst(mp.basic_estimate, gst_rate(rows, mp.gst_category, mp.received_date) or rate))}


def all_steps(db, org):
    from app.api.v1.monitoring import steps_by_stage
    return steps_by_stage(db, org, include_inactive=True)


def milestones(steps: dict, route: str, values: dict, today: date) -> tuple[list[dict], dict]:
    """Stage-wise milestones with status and delay; returns (stages, summary)."""
    out, seq, current, overdue, done_n, total = [], 0, None, 0, 0, 0
    for st, key, label in STAGES:
        items = []
        for s in steps.get(st, []):
            v = values.get(s.key)
            if not s.active and not v:
                continue
            applicable = bool(s.active and getattr(s, route, False))
            amount = stage_amount(v) if s.data_field == "Amount" else None
            actual = v.on_date if v else None
            target = v.target_date if v else None
            done = (amount is not None) if s.data_field == "Amount" else bool(actual)
            delay = 0
            if not applicable:
                status = "N/A"
            elif done:
                delay = max((actual - target).days, 0) if (actual and target) else 0
                status = f"Done · {delay} day(s) late" if delay else "Done"
            elif target and target < today:
                delay = (today - target).days
                status = "Overdue"
            else:
                status = "Due" if target else "Pending"
            if applicable:
                seq += 1
                total += 1
                done_n += 1 if done else 0
                overdue += 1 if status == "Overdue" else 0
                if not done and current is None:
                    current = {"no": s.no, "key": s.key, "name": s.name, "stage": label, "stage_no": st, "target": iso(target)}
            items.append({"key": s.key, "no": s.no, "seq": seq if applicable else None, "name": s.name, "kind": s.data_field,
                          "applicable": applicable, "target": iso(target), "actual": iso(actual), "amount": F(amount),
                          "remark": (v.remark or "") if v else "", "done": done, "status": status, "delay_days": delay,
                          "updated_by": v.updated_by if v else None, "updated_at": v.updated_at.isoformat() if v and v.updated_at else None})
        out.append({"key": key, "stage": st, "label": label, "items": items,
                    "done": sum(1 for i in items if i["applicable"] and i["done"]), "total": sum(1 for i in items if i["applicable"])})
    return out, {"current": current, "overdue": overdue, "done": done_n, "total": total,
                 "current_stage": current["stage"] if current else ("All milestones complete" if total else "—"),
                 "current_stage_no": current["stage_no"] if current else R.STAGE2}


def tender_dates(values: dict) -> dict:
    g = lambda k: values[k].on_date if values.get(k) else None  # noqa: E731
    ra = g(RA_KEYS[0]) or g(RA_KEYS[1])
    opening = values.get(OPENING_KEY)
    return {"nit_date": iso(g(NIT_KEY)), "offer_opening_date": iso(g(OPENING_KEY)), "ra_date": iso(ra),
            "sch_tod": iso(opening.target_date if opening else None), "act_tod": iso(g(OPENING_KEY))}


def latest_remark(values: dict) -> dict | None:
    rows = [v for v in values.values() if (v.remark or "").strip()]
    if not rows:
        return None
    v = max(rows, key=lambda x: x.updated_at or datetime.min.replace(tzinfo=timezone.utc))
    return {"text": v.remark.strip(), "by": v.updated_by, "at": v.updated_at.isoformat() if v.updated_at else None}


class Ctx:
    """Everything the read views need, loaded once per request."""
    def __init__(self, db, a: MmAccess, mps: list[MmProject]):
        self.a, self.db = a, db
        ids = [m.project_id for m in mps]
        self.projects = {p.id: p for p in db.scalars(select(Project).where(Project.id.in_(ids)))} if ids else {}
        self.pms = {p.project_id: p for p in db.scalars(select(PmProject).where(PmProject.project_id.in_(ids)))} if ids else {}
        self.values = value_map(db, ids)
        self.gst = gst_rows(db, a.org)
        self.steps = all_steps(db, a.org)
        self.names = user_names(db, a.org)
        emp_ids = {m.spoc_employee_id for m in mps if m.spoc_employee_id}
        self.emps = {e.id: e for e in db.scalars(select(Employee).where(Employee.id.in_(emp_ids)))} if emp_ids else {}
        dept_ids = {m.spoc_department_id for m in mps if m.spoc_department_id}
        self.depts = {n.id: n.name for n in db.scalars(select(OrganizationNode).where(OrganizationNode.id.in_(dept_ids)))} if dept_ids else {}
        self.ats: dict[str, list[MmAtRecord]] = {}
        if ids:
            for r in db.scalars(select(MmAtRecord).where(MmAtRecord.organization_id == a.org, MmAtRecord.status == "Active",
                                                         MmAtRecord.project_id.in_(ids)).order_by(MmAtRecord.sl_no)):
                self.ats.setdefault(r.project_id, []).append(r)
        self.last_hist = dict(db.execute(select(MmChainHistory.project_id, func.max(MmChainHistory.at)).where(
            MmChainHistory.organization_id == a.org).group_by(MmChainHistory.project_id)).all())


def last_change(ctx: Ctx, mp: MmProject) -> dict:
    """Latest change across registration, milestone values and A/T records (with who made it)."""
    cands = [(mp.updated_at, ctx.names.get(mp.updated_by))]
    cands += [(v.updated_at, v.updated_by) for v in ctx.values.get(mp.project_id, {}).values() if v.updated_at]
    cands += [(r.updated_at, ctx.names.get(r.updated_by)) for r in ctx.ats.get(mp.project_id, []) if r.updated_at]
    cands = [(t if t.tzinfo else t.replace(tzinfo=timezone.utc), b) for t, b in cands if t]
    if not cands:
        return {"at": None, "by": None}
    t, b = max(cands, key=lambda x: x[0])
    return {"at": t.isoformat(), "by": b}


def row(ctx: Ctx, mp: MmProject, full: bool = False) -> dict:
    p, pm = ctx.projects.get(mp.project_id), ctx.pms.get(mp.project_id)
    values = ctx.values.get(mp.project_id, {})
    route = pm.route if pm else ROUTE_OF_TYPE.get(mp.project_type, "plant")
    stages, summ = milestones(ctx.steps, route, values, ctx.a.today)
    est = estimate(mp, values, ctx.gst, ctx.a.today)
    spoc = ctx.emps.get(mp.spoc_employee_id)
    ats = ctx.ats.get(mp.project_id, [])
    issued = [r for r in ats if r.at_no and r.at_date]
    latest_at = max(ats, key=lambda r: (r.updated_at or datetime.min.replace(tzinfo=timezone.utc))) if ats else None
    lr = latest_remark(values)
    out = {
        "project_id": mp.project_id, "sl_no": mp.sl_no, "business_no": pm.business_no if pm else mp.indent_no, "reg_no": pm.project_no if pm else None, "indent_no": mp.indent_no,
        "name": p.name if p else "", "description": (p.description or "") if p else "",
        "indenting_department": mp.indenting_department, "spoc_department_id": mp.spoc_department_id,
        "spoc_department": ctx.depts.get(mp.spoc_department_id), "spoc_employee_id": mp.spoc_employee_id,
        "spoc_name": (spoc.full_name or spoc.employee_number) if spoc else None, "spoc_mobile": spoc.mobile if spoc else None,
        "spoc_email": spoc.email if spoc else None, "project_type": mp.project_type, "contract_type": p.contract_type if p else None, "sanction_type": mp.sanction_type,
        "tender_mode": mp.tender_mode, "estimate_itc": F(mp.estimate_itc), "basic_estimate": F(mp.basic_estimate), "gst_category": mp.gst_category, "received_date": iso(mp.received_date),
        "dealing_officer_id": mp.dealing_officer_id, "dealing_officer": ctx.names.get(mp.dealing_officer_id),
        "route": route, "route_name": R.ROUTES.get(route, route),
        "monitoring_stage": ("Project Dropped" if pm.dropped else R.STAGES[pm.stage]) if pm else None,
        "dropped": bool(pm and pm.dropped),
        "estimate": est, "current_activity": summ["current"], "current_stage": summ["current_stage"],
        "milestones_done": summ["done"], "milestones_total": summ["total"], "overdue": summ["overdue"],
        "delay_days": max((i["delay_days"] for s in stages for i in s["items"] if i["status"] == "Overdue"), default=0),
        **tender_dates(values),
        "bid_validity_date": iso(latest_at.bid_validity_date) if latest_at else None,
        "at_records": len(ats), "at_issued": len(issued),
        "at_status": "A/T Issued" if issued else ("Tendered" if ats else "Not in A/T Register"),
        "order_net": F(sum((r.order_net or 0) for r in issued)) if issued else None,
        "savings": F(Decimal(str(est["net"])) - sum((r.order_net or 0) for r in issued)) if issued and est["net"] is not None else None,
        "remarks": lr["text"] if lr else (mp.remarks or ""),
        "created_at": iso(mp.created_at), "created_by": ctx.names.get(mp.created_by),
        "updated_at": iso(mp.updated_at), "updated_by": ctx.names.get(mp.updated_by),
        "last_change": last_change(ctx, mp), "version": mp.version,
        "can_edit": can_edit_project(ctx.a, mp) and not (pm and pm.dropped) and (can_register(ctx.a) or can_stage(ctx.a)),
    }
    out["present_status"] = (f"{summ['current']['no']} – {summ['current']['name']} ({summ['current']['stage']})"
                             if summ["current"] else ("A/T issued" if issued else summ["current_stage"]))
    if full:
        out["stages"] = stages
        out["ats"] = [{"id": r.id, "sl_no": r.sl_no, "tender_no": r.tender_no, "tender_date": iso(r.tender_date), "at_no": r.at_no,
                       "at_date": iso(r.at_date), "contractor": r.contractor, "order_net": F(r.order_net), "order_gross": F(r.order_gross),
                       "bid_validity_date": iso(r.bid_validity_date)} for r in ats]
    return out


def visible_projects(db, a: MmAccess, ids=None) -> list[MmProject]:
    q = select(MmProject).where(a.visible(MmProject))
    if ids is not None:
        q = q.where(MmProject.project_id.in_(ids))
    return list(db.scalars(q.order_by(MmProject.sl_no)))


def get_mp(db, a: MmAccess, pid: str) -> MmProject:
    rows = visible_projects(db, a, [pid])
    if not rows:
        raise HTTPException(404, "Registered project not found")
    return rows[0]


def detail(db, a: MmAccess, pid: str) -> dict:
    mp = get_mp(db, a, pid)
    ctx = Ctx(db, a, [mp])
    out = row(ctx, mp, full=True)
    out["history"] = [{"at": h.at.isoformat(), "by": h.by_name, "action": h.action, "changes": h.changes, "remark": h.remark}
                      for h in db.scalars(select(MmChainHistory).where(MmChainHistory.project_id == pid).order_by(MmChainHistory.at.desc()))]
    out["revisions"] = [revision_json(r) for r in db.scalars(select(MmEstimateRevision).where(MmEstimateRevision.project_id == pid)
                                                              .order_by(MmEstimateRevision.requested_at.desc()))]
    out["can_stage"] = out["can_edit"] and can_stage(a)
    out["can_register"] = out["can_edit"] and can_register(a)
    out["can_authorise"] = can_authorise(a)
    return out


def hist(db, a: MmAccess, pid: str, action: str, changes: dict | None = None, remark: str = ""):
    db.add(MmChainHistory(organization_id=a.org, project_id=pid, at=now(), by_id=a.id, by_name=a.name, action=action,
                          changes=changes or {}, remark=remark))


# ------------------------------------------------------------------ live values for the A/T Register
def live_for_at(db, org: str, project_ids, today: date) -> dict:
    """project id -> fetched values for A/T records linked to a registered project."""
    ids = [p for p in set(project_ids) if p]
    if not ids:
        return {}
    mps = list(db.scalars(select(MmProject).where(MmProject.project_id.in_(ids))))
    if not mps:
        return {}
    projects = {p.id: p for p in db.scalars(select(Project).where(Project.id.in_([m.project_id for m in mps])))}
    values = value_map(db, [m.project_id for m in mps])
    rows = gst_rows(db, org)
    out = {}
    for mp in mps:
        est = estimate(mp, values.get(mp.project_id, {}), rows, today)
        p = projects.get(mp.project_id)
        out[mp.project_id] = {"indent_no": mp.indent_no, "indenting_department": mp.indenting_department,
                              "description": (p.description or p.name) if p else "", "project_name": p.name if p else "",
                              "sanction_type": mp.sanction_type, "project_type": mp.project_type,
                              "dealing_officer_id": mp.dealing_officer_id,
                              "estimate_net": est["net"], "estimate_gross": est["gross"], "estimate_source": est["source"],
                              "gst_rate": est["gst_rate"], "estimate_frozen": est["frozen"],
                              **tender_dates(values.get(mp.project_id, {}))}
    return out


# ------------------------------------------------------------------ stage sync & freeze (also used by other pages)
def sync_stage(db, a, pid: str, by_name: str | None = None) -> str | None:
    """Move the project's lifecycle stage forward to the stage of its current activity (pre-execution only)."""
    from app.api.v1.monitoring import sync_project
    pm, p = db.get(PmProject, pid), db.get(Project, pid)
    if not pm or not p or pm.dropped or pm.stage >= R.ONGOING:
        return None
    _, summ = milestones(all_steps(db, p.organization_id), pm.route, value_map(db, [pid]).get(pid, {}), performance_today(db, a))
    target = max(summ["current_stage_no"], R.FORMULATION)
    if target <= pm.stage:
        return None
    old = pm.stage
    pm.stage = target
    sync_project(db, p, pm, performance_today(db, a))
    db.add(PmHistory(organization_id=p.organization_id, project_id=pid, on_date=performance_today(db, a), from_stage=R.STAGES[old],
                     to_stage=R.STAGES[target], action=f"Moved to {R.STAGES[target]} (Project MM milestones)", by_name=by_name or a.name, remark=""))
    return R.STAGES[target]


def performance_today(db, a) -> date:
    return getattr(a, "today", None) or performance.today(db, a.user)


def freeze_if_due(db, pid: str, by_name: str) -> bool:
    """Final Freeze Rule: the first Stage-II Cost becomes the final approved estimate."""
    mp = db.get(MmProject, pid)
    if not mp or mp.final_estimate is not None:
        return False
    amt = stage_amount(db.get(PmApprovalValue, (pid, "stage2_cost")))
    if amt is None:
        return False
    rows = gst_rows(db, mp.organization_id)
    mp.final_estimate, mp.final_gst_rate = amt, gst_rate(rows, mp.gst_category, date.today())
    mp.frozen_at, mp.frozen_by = now(), by_name
    db.add(MmChainHistory(organization_id=mp.organization_id, project_id=pid, at=now(), by_id=None, by_name=by_name,
                          action="Estimate frozen", changes={"final_estimate": [None, float(amt)]},
                          remark="Stage-II Cost entered: final approved estimate"))
    return True


def guard_frozen(db, pid: str, new_amount: Decimal | None):
    """After the freeze the Stage-II Cost changes only through an approved revision."""
    mp = db.get(MmProject, pid)
    if mp and mp.final_estimate is not None and (new_amount is None or new_amount.quantize(TWO) != mp.final_estimate.quantize(TWO)):
        raise HTTPException(409, "The Stage-II Cost is the final approved estimate and is frozen. "
                                 "Request an estimate revision (Project MM → Project Stage Management) with the reason")


# ------------------------------------------------------------------ meta & lookups
@router.get("/meta")
def meta(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    rows = gst_rows(db, a.org)
    depts = department_choices(db, a.org)
    steps = all_steps(db, a.org)
    master = [{"stage": label, "key": key, "items": [{"no": s.no, "key": s.key, "name": s.name, "kind": s.data_field, "active": s.active,
                                                      "plant": s.plant, "corporate": s.corporate, "board": s.board} for s in steps[st]]}
              for st, key, label in STAGES]
    return ok({"projectTypes": PROJECT_TYPES, "sanctionTypes": SANCTION_TYPES, "tenderModes": tender_modes(db, a.org), "departments": depts,
               "gst": gst_categories(rows, a.today), "officers": officers(db, a.org), "stageMaster": master,
               "vendors": [vendor_json(v) for v in db.scalars(select(MmVendor).where(MmVendor.organization_id == a.org,
                                                                                    MmVendor.is_active.is_(True)).order_by(MmVendor.name))],
               "canRegister": can_register(a), "canStage": can_stage(a), "canAuthorise": can_authorise(a), "admin": a.admin,
               "canVendors": a.admin or can_register(a) or can_stage(a), "today": a.today.isoformat(), "userId": a.id})


@router.get("/spoc")
def spoc(department_id: str, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Employees of the SPOC department (Employee Master) with mobile and email."""
    node = db.get(OrganizationNode, department_id)
    if not node or node.organization_id != a.org:
        raise HTTPException(404, "Department not found")
    emps = db.scalars(select(Employee).where(Employee.organization_id == a.org, Employee.department_id == department_id,
                                             Employee.deleted_at.is_(None), Employee.status.in_(("Active", "Transferred")))
                      .order_by(Employee.full_name))
    return ok([{"id": e.id, "name": e.full_name or e.employee_number, "number": e.employee_number, "mobile": e.mobile,
                "email": e.email} for e in emps])


# ------------------------------------------------------------------ 1. Project Registration
class RegistrationIn(Input):
    indent_no: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=4000)
    indenting_department_id: str
    spoc_department_id: str
    spoc_employee_id: str | None = None
    project_type: Literal["Plant AMR", "Corporate AMR"]
    contract_type: Literal["EPC", "COM", "BOM", "BOO"] | None = None
    sanction_type: str = Field(min_length=1, max_length=30)
    estimate_itc: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    basic_estimate: Decimal = Field(ge=0, max_digits=18, decimal_places=2)
    tender_mode: str | None = Field(default=None, max_length=30)
    gst_category: str = Field(default="Standard", min_length=1, max_length=80)
    received_date: date
    dealing_officer_id: str | None = None
    remarks: str = Field(default="", max_length=4000)
    project_id: str | None = None  # register an existing (pre-execution) Project List project
    version: int | None = None

    @field_validator("indent_no", "name")
    @classmethod
    def strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Required")
        return v


def _dept(db, a: MmAccess, key: str, label: str) -> OrganizationNode:
    n = db.get(OrganizationNode, key)
    if not n or n.organization_id != a.org or n.kind != "department" or not n.is_active:
        raise HTTPException(422, f"Choose an active {label}")
    return n


def _check(db, a: MmAccess, body: RegistrationIn, pid: str | None):
    if body.sanction_type not in SANCTION_TYPES:
        raise HTTPException(422, "Choose a Type of Sanction from the list")
    if body.received_date > a.today:
        raise HTTPException(422, "Indent Received Date cannot be in the future")
    check_reference(db, a.org, pid or body.project_id, body.indent_no)
    dup = db.scalar(select(MmProject.project_id).where(MmProject.organization_id == a.org,
                                                       func.lower(MmProject.indent_no) == body.indent_no.lower()))
    if dup and dup != pid:
        raise HTTPException(409, f"Indent No. / PR No. {body.indent_no} is already registered")
    if body.tender_mode and body.tender_mode not in tender_modes(db, a.org):
        if not pid or db.get(MmProject, pid).tender_mode != body.tender_mode:
            raise HTTPException(422, "Choose an active mode of tender")
    if body.estimate_itc is None and gst_rate(gst_rows(db, a.org), body.gst_category, a.today) is None:
        raise HTTPException(422, "Choose a GST category from the GST Master")
    if body.dealing_officer_id and body.dealing_officer_id not in {o["id"] for o in officers(db, a.org)}:
        raise HTTPException(422, "The Dealing Officer must be an active user with A/T Register edit access")
    if body.spoc_employee_id:
        e = db.get(Employee, body.spoc_employee_id)
        if not e or e.organization_id != a.org or e.department_id != body.spoc_department_id:
            raise HTTPException(422, "The SPOC must be an employee of the SPOC Department")


def _route(pm: PmProject | None, project_type: str) -> str:
    if pm and pm.route == "board" and project_type == "Corporate AMR":
        return "board"
    return ROUTE_OF_TYPE[project_type]


@router.get("/projects")
def list_projects(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    mps = visible_projects(db, a)
    ctx = Ctx(db, a, mps)
    return ok([row(ctx, m) for m in mps])


@router.get("/projects/{pid}")
def project(pid: str, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    return ok(detail(db, a, pid))


@router.get("/unregistered")
def unregistered(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Pre-execution Project List projects that have no Project MM registration yet (to register them)."""
    if not can_register(a):
        return ok([])
    from app.api.v1.monitoring import materialize
    materialize(db, a.org, a.today)
    have = set(db.scalars(select(MmProject.project_id).where(MmProject.organization_id == a.org)))
    rows = db.execute(select(Project, PmProject).join(PmProject, PmProject.project_id == Project.id).where(
        Project.organization_id == a.org, Project.is_active.is_(True), PmProject.dropped.is_(False), PmProject.stage < R.ONGOING)
        .order_by(PmProject.project_no)).all()
    return ok([{"id": p.id, "reg_no": m.project_no, "name": p.name, "description": p.description or "", "pr_no": m.pr_no,
                "department_id": p.department_id, "stage": R.STAGES[m.stage],
                "cost": F(p.project_value), "contract_type": p.contract_type} for p, m in rows if p.id not in have])


@router.post("/projects", status_code=201)
def register(body: RegistrationIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    from app.api.v1.monitoring import next_no, settings_of, sync_project
    if not can_register(a):
        raise HTTPException(403, "Your role cannot register projects in Project MM")
    performance.lock(db, a.user)
    _check(db, a, body, None)
    dept = _dept(db, a, body.indenting_department_id, "Indenting Department")
    _dept(db, a, body.spoc_department_id, "SPOC Department")
    st = settings_of(db, a.org)
    if body.project_id:
        p, pm = db.get(Project, body.project_id), db.get(PmProject, body.project_id)
        if not p or not pm or p.organization_id != a.org or not p.is_active or pm.dropped or pm.stage >= R.ONGOING:
            raise HTTPException(422, "Choose a pre-execution project from the Project List")
        if db.get(MmProject, p.id):
            raise HTTPException(409, "This project is already registered in Project MM")
        p.name, p.department_id, p.plant_id = body.name, dept.id, dept.parent_id
        p.description = body.description.strip() or p.description
        if p.project_value is None:
            p.project_value = body.basic_estimate
        p.updated_by = a.id
    else:
        status = db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id == a.org, ProjectStatus.is_active.is_(True),
                                                       ProjectStatus.is_closed.is_(False)).order_by(ProjectStatus.code.desc()))
        if not status:
            raise HTTPException(422, "An active project status must be configured (Project Master)")
        p = Project(organization_id=a.org, code="PRJ_" + uuid.uuid4().hex[:16], name=body.name, status_id=status.id,
                    plant_id=dept.parent_id, department_id=dept.id, project_value=body.basic_estimate,
                    description=body.description.strip() or None, lifecycle_status="Formulation", created_by=a.id, updated_by=a.id)
        db.add(p)
        db.flush()
        pm = PmProject(project_id=p.id, organization_id=a.org, project_no=next_no(db, a.org, st.id_prefix, a.today), stage=R.REGISTRATION,
                       route=ROUTE_OF_TYPE[body.project_type], dropped=False, delay_reason="", progress=Decimal(0), registered_on=a.today)
        db.add(pm)
        db.flush()
        db.add(PmHistory(organization_id=a.org, project_id=p.id, on_date=a.today, from_stage="", to_stage=R.STAGES[R.REGISTRATION],
                         action="Project registered (Project MM)", by_name=a.name, remark=f"Indent / PR No. {body.indent_no}"))
    if body.contract_type is not None:
        p.contract_type = body.contract_type
    pm.route, pm.pr_no, pm.dept_name = _route(pm, body.project_type), body.indent_no, dept.name
    sl = (db.scalar(select(func.max(MmProject.sl_no)).where(MmProject.organization_id == a.org)) or 0) + 1
    officer = body.dealing_officer_id or (a.id if a.has("mm.atr.edit") else None)
    mp = MmProject(project_id=p.id, organization_id=a.org, sl_no=sl, indent_no=body.indent_no, indenting_department=dept.name,
                   spoc_department_id=body.spoc_department_id, spoc_employee_id=body.spoc_employee_id, project_type=body.project_type,
                   tender_mode=body.tender_mode, sanction_type=body.sanction_type, basic_estimate=body.basic_estimate, estimate_itc=body.estimate_itc, gst_category=body.gst_category,
                   received_date=body.received_date, dealing_officer_id=officer, remarks=body.remarks.strip() or None,
                   created_at=now(), created_by=a.id, updated_at=now(), updated_by=a.id, version=1)
    db.add(mp)
    db.flush()
    hist(db, a, p.id, "Registered", {"indent_no": [None, body.indent_no], "basic_estimate": [None, float(body.basic_estimate)]})
    sync_stage(db, a, p.id)
    sync_project(db, p, pm, a.today)
    db.flush()
    audit(db, request, a.user, "mm.project_registered", p, new={"indent_no": body.indent_no, "sl_no": sl, "reg_no": pm.project_no})
    return ok(detail(db, a, p.id), f"Registered: {body.indent_no}")


@router.put("/projects/{pid}")
def update_registration(pid: str, body: RegistrationIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    performance.lock(db, a.user)
    mp = get_mp(db, a, pid)
    if not (can_register(a) and can_edit_project(a, mp)):
        raise HTTPException(403, "You cannot change this registration")
    if body.version is not None and body.version != mp.version:
        raise HTTPException(409, "This registration changed meanwhile. Refresh and try again")
    _check(db, a, body, pid)
    dept = _dept(db, a, body.indenting_department_id, "Indenting Department")
    _dept(db, a, body.spoc_department_id, "SPOC Department")
    p, pm = db.get(Project, pid), db.get(PmProject, pid)
    if pm and pm.dropped:
        raise HTTPException(400, "A dropped project cannot be edited")
    if body.dealing_officer_id != mp.dealing_officer_id and not (a.admin or a.all or mp.created_by == a.id):
        raise HTTPException(403, "Only the Department Head, an administrator or the registering user can reassign the Dealing Officer")
    old = {"indent_no": mp.indent_no, "name": p.name, "description": p.description or "", "indenting_department": mp.indenting_department,
           "spoc_department_id": mp.spoc_department_id, "spoc_employee_id": mp.spoc_employee_id, "project_type": mp.project_type,
           "sanction_type": mp.sanction_type, "basic_estimate": float(mp.basic_estimate), "gst_category": mp.gst_category,
           "received_date": mp.received_date.isoformat(), "dealing_officer_id": mp.dealing_officer_id, "remarks": mp.remarks or ""}
    new = {"indent_no": body.indent_no, "name": body.name, "description": body.description.strip(), "indenting_department": dept.name,
           "spoc_department_id": body.spoc_department_id, "spoc_employee_id": body.spoc_employee_id, "project_type": body.project_type,
           "sanction_type": body.sanction_type, "basic_estimate": float(body.basic_estimate), "gst_category": body.gst_category,
           "received_date": body.received_date.isoformat(), "dealing_officer_id": body.dealing_officer_id, "remarks": body.remarks.strip()}
    if "tender_mode" in body.model_fields_set:
        old["tender_mode"], new["tender_mode"] = mp.tender_mode, body.tender_mode
        mp.tender_mode = body.tender_mode
    if "estimate_itc" in body.model_fields_set:
        old["estimate_itc"] = F(mp.estimate_itc)
        new["estimate_itc"] = F(body.estimate_itc)
        mp.estimate_itc = body.estimate_itc
    if "contract_type" in body.model_fields_set and body.contract_type is not None:
        old["contract_type"], new["contract_type"] = p.contract_type, body.contract_type
    changes = {k: [old[k], new[k]] for k in old if old[k] != new[k]}
    if not changes:
        return ok(detail(db, a, pid), "No changes")
    mp.indent_no, mp.indenting_department = body.indent_no, dept.name
    mp.spoc_department_id, mp.spoc_employee_id = body.spoc_department_id, body.spoc_employee_id
    mp.project_type, mp.sanction_type, mp.basic_estimate = body.project_type, body.sanction_type, body.basic_estimate
    mp.gst_category, mp.received_date, mp.dealing_officer_id = body.gst_category, body.received_date, body.dealing_officer_id
    mp.remarks = body.remarks.strip() or None
    mp.updated_at, mp.updated_by, mp.version = now(), a.id, mp.version + 1
    p.name, p.description, p.department_id, p.plant_id, p.updated_by = body.name, body.description.strip() or None, dept.id, dept.parent_id, a.id
    if "contract_type" in changes:
        p.contract_type = body.contract_type
    if pm:
        pm.pr_no, pm.dept_name, pm.route = body.indent_no, dept.name, _route(pm, body.project_type)
    hist(db, a, pid, "Registration updated", changes)
    db.flush()
    audit(db, request, a.user, "mm.project_registration_updated", p, new={"indent_no": mp.indent_no, "fields": sorted(changes)})
    return ok(detail(db, a, pid), "Registration saved")


# ------------------------------------------------------------------ 2. Project Stage Management
class MilestoneIn(Input):
    key: str
    target: date | None = None
    actual: date | None = None
    amount: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)  # ₹, net of ITC
    remark: str = Field(default="", max_length=1000)


class MilestonesIn(Input):
    values: list[MilestoneIn] = Field(max_length=120)


@router.put("/projects/{pid}/milestones")
def save_milestones(pid: str, body: MilestonesIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    mp = get_mp(db, a, pid)
    pm = db.get(PmProject, pid)
    if not (can_stage(a) and can_edit_project(a, mp)):
        raise HTTPException(403, "You cannot enter milestones for this project")
    if pm and pm.dropped:
        raise HTTPException(400, "This project has been dropped")
    performance.lock(db, a.user)
    steps = {s.key: s for st in all_steps(db, a.org).values() for s in st}
    changes: dict = {}
    for v in body.values:
        s = steps.get(v.key)
        if not s:
            raise HTTPException(422, f"Unknown milestone: {v.key}")
        label = f"{s.no} – {s.name}"
        if v.actual and v.actual > a.today:
            raise HTTPException(422, f"'{label}': the actual date cannot be in the future")
        if s.data_field == "Amount":
            v.actual = v.actual if v.actual else None
        elif v.amount is not None:
            raise HTTPException(422, f"'{label}' takes a date, not an amount")
        row_ = db.get(PmApprovalValue, (pid, v.key))
        old_amt = stage_amount(row_) if row_ else None
        amount = v.amount if (v.amount is not None and v.amount > 0) else None
        if v.key == "stage2_cost":
            if mp.final_estimate is not None:
                guard_frozen(db, pid, amount)
        before = (row_.target_date, row_.on_date, old_amt, (row_.remark or "")) if row_ else (None, None, None, "")
        after = (v.target, v.actual, amount, v.remark.strip())
        if before == after:
            continue
        if not row_:
            row_ = PmApprovalValue(project_id=pid, step_key=v.key, remark="")
            db.add(row_)
        row_.target_date, row_.on_date, row_.remark = v.target, v.actual, v.remark.strip()
        if s.data_field == "Amount":
            row_.amount_rs = amount
            row_.gross = (amount / CRORE).quantize(Decimal("0.0001"), ROUND_HALF_UP) if amount is not None else None
        row_.updated_by, row_.updated_at = a.name, now()
        fmt = lambda t: [x.isoformat() if hasattr(x, "isoformat") else (float(x) if isinstance(x, Decimal) else x) for x in t]  # noqa: E731
        changes[label] = [fmt(before), fmt(after)]
    if not changes:
        return ok(detail(db, a, pid), "No changes")
    db.flush()
    hist(db, a, pid, "Milestones updated", changes)
    frozen = freeze_if_due(db, pid, a.name)
    moved = sync_stage(db, a, pid)
    mp.updated_at, mp.updated_by = now(), a.id
    db.flush()
    audit(db, request, a.user, "mm.milestones_saved", db.get(Project, pid), new={"indent_no": mp.indent_no, "items": sorted(changes)})
    msg = f"{len(changes)} milestone(s) saved"
    if frozen:
        msg += " · Stage-II Cost entered: the estimate is now final (frozen)"
    if moved:
        msg += f" · project moved to {moved}"
    return ok(detail(db, a, pid), msg)


# ------------------------------------------------------------------ estimate revisions (after the freeze)
class RevisionIn(Input):
    new_value: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    reason: str = Field(min_length=5, max_length=2000)


class DecisionIn(Input):
    approve: bool
    note: str = Field(default="", max_length=2000)


def revision_json(r: MmEstimateRevision) -> dict:
    return {"id": r.id, "project_id": r.project_id, "old_value": F(r.old_value), "new_value": F(r.new_value), "reason": r.reason,
            "status": r.status, "requested_by": r.requested_by, "requested_at": iso(r.requested_at), "decided_by": r.decided_by,
            "decided_at": iso(r.decided_at), "decision_note": r.decision_note}


@router.post("/projects/{pid}/revisions", status_code=201)
def request_revision(pid: str, body: RevisionIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    mp = get_mp(db, a, pid)
    if not ((can_stage(a) and can_edit_project(a, mp)) or can_authorise(a)):
        raise HTTPException(403, "You cannot request a revision for this project")
    if mp.final_estimate is None:
        raise HTTPException(400, "The estimate is not frozen yet: enter the stage costs in Project Stage Management")
    if db.scalar(select(MmEstimateRevision.id).where(MmEstimateRevision.project_id == pid, MmEstimateRevision.status == "Pending")):
        raise HTTPException(409, "A revision request is already pending for this project")
    if body.new_value.quantize(TWO) == mp.final_estimate.quantize(TWO):
        raise HTTPException(422, "The revised value is the same as the final approved estimate")
    r = MmEstimateRevision(organization_id=a.org, project_id=pid, old_value=mp.final_estimate, new_value=body.new_value,
                           reason=body.reason.strip(), status="Pending", requested_by=a.name, requested_by_id=a.id, requested_at=now())
    db.add(r)
    hist(db, a, pid, "Revision requested", {"final_estimate": [float(mp.final_estimate), float(body.new_value)]}, body.reason.strip())
    db.flush()
    audit(db, request, a.user, "mm.estimate_revision_requested", r, new={"indent_no": mp.indent_no, "new_value": float(body.new_value)})
    return ok(revision_json(r), "Revision request sent for authorisation")


@router.get("/revisions")
def revisions(status: str | None = None, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    visible = {m.project_id: m for m in visible_projects(db, a)}
    q = select(MmEstimateRevision).where(MmEstimateRevision.organization_id == a.org)
    if status:
        q = q.where(MmEstimateRevision.status == status)
    names = {p.id: p.name for p in db.scalars(select(Project).where(Project.id.in_(list(visible))))} if visible else {}
    out = []
    for r in db.scalars(q.order_by(MmEstimateRevision.requested_at.desc())):
        if r.project_id in visible or can_authorise(a):
            mp = visible.get(r.project_id) or db.get(MmProject, r.project_id)
            out.append({**revision_json(r), "indent_no": mp.indent_no if mp else "", "name": names.get(r.project_id) or (db.get(Project, r.project_id).name)})
    return ok({"rows": out, "canAuthorise": can_authorise(a)})


@router.post("/revisions/{rid}/decide")
def decide_revision(rid: str, body: DecisionIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not can_authorise(a):
        raise HTTPException(403, "Only an authoriser (Admin or 'Approve estimate revisions') can decide revisions")
    r = db.get(MmEstimateRevision, rid)
    if not r or r.organization_id != a.org:
        raise HTTPException(404, "Revision not found")
    if r.status != "Pending":
        raise HTTPException(400, "This revision has already been decided")
    if r.requested_by_id == a.id and not a.admin:
        raise HTTPException(403, "A revision must be authorised by someone other than the requester")
    if not body.approve and not body.note.strip():
        raise HTTPException(422, "Give the reason for rejecting the revision")
    mp = db.get(MmProject, r.project_id)
    r.status, r.decided_by, r.decided_at, r.decision_note = ("Approved" if body.approve else "Rejected"), a.name, now(), body.note.strip() or None
    if body.approve:
        old = mp.final_estimate
        mp.final_estimate = r.new_value
        mp.updated_at, mp.updated_by, mp.version = now(), a.id, mp.version + 1
        v = db.get(PmApprovalValue, (r.project_id, "stage2_cost"))
        if not v:
            v = PmApprovalValue(project_id=r.project_id, step_key="stage2_cost", remark="")
            db.add(v)
        v.amount_rs, v.gross = r.new_value, (r.new_value / CRORE).quantize(Decimal("0.0001"), ROUND_HALF_UP)
        v.updated_by, v.updated_at = a.name, now()
        hist(db, a, r.project_id, "Revision approved", {"final_estimate": [F(old), F(r.new_value)]}, f"{r.reason} · {body.note.strip()}".strip(" ·"))
    else:
        hist(db, a, r.project_id, "Revision rejected", {}, body.note.strip())
    db.flush()
    audit(db, request, a.user, "mm.estimate_revision_" + ("approved" if body.approve else "rejected"), r,
          new={"indent_no": mp.indent_no, "new_value": F(r.new_value)})
    return ok(revision_json(r), "Revision approved: final estimate updated" if body.approve else "Revision rejected")


# ------------------------------------------------------------------ 4. Indent Summary (view only) and 5. Timeline & MIS
SUMMARY_COLUMNS = [("sl_no", "Sl. No."), ("description", "Description"), ("indenting_department", "Indenting Department"),
                   ("dealing_officer", "DO"), ("indent_no", "Indent No. / PR No."), ("received_date", "Received Date"),
                   ("estimate_net", "Estimate LCNITC (₹)"), ("estimate_gross", "Gross Estimate incl. GST (₹)"), ("nit_date", "NIT Date"),
                   ("sch_tod", "Scheduled TOD"), ("act_tod", "Actual TOD"), ("ra_date", "RA / Price Bid Opening Date"),
                   ("bid_validity_date", "Bid Validity Date"), ("present_status", "Present Status"), ("remarks", "Remarks"),
                   ("last_changed", "Last Changed By / On")]


def summary_rows(db, a: MmAccess) -> list[dict]:
    mps = visible_projects(db, a)
    ctx = Ctx(db, a, mps)
    out = []
    for i, m in enumerate(mps, start=1):
        r = row(ctx, m)
        out.append({**r, "serial": i, "description": r["description"] or r["name"], "estimate_net": r["estimate"]["net"],
                    "estimate_gross": r["estimate"]["gross"], "estimate_source": r["estimate"]["source"], "frozen": r["estimate"]["frozen"]})
    return out


@router.get("/summary")
def summary(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    return ok({"rows": summary_rows(db, a), "columns": [{"key": k, "label": l} for k, l in SUMMARY_COLUMNS]})


@router.get("/summary/export")
def summary_export(request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    rows = summary_rows(db, a)
    wb = Workbook()
    ws = wb.active
    ws.title = "Indent Summary"
    ws.append([l for _, l in SUMMARY_COLUMNS])
    for c in ws[1]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F2A4A"), Alignment(wrap_text=True, vertical="center")
    for r in rows:
        line = []
        for k, _ in SUMMARY_COLUMNS:
            v = r.get(k)
            if k == "sl_no":
                v = r["serial"]
            elif k == "last_changed":
                lc = r["last_change"]
                v = f"{lc['by'] or ''} · {datetime.fromisoformat(lc['at']).astimezone():%d-%m-%Y %H:%M}" if lc["at"] else ""
            elif k.endswith("_date") or k in ("sch_tod", "act_tod"):
                v = datetime.fromisoformat(v).strftime("%d-%m-%Y") if v else ""
            line.append("" if v is None else v)
        ws.append(line)
    for col in ("G", "H"):
        for c in ws[col][1:]:
            c.number_format = '"₹" #,##,##0.00'
    for i in range(1, len(SUMMARY_COLUMNS) + 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = 16
    ws.freeze_panes = "B2"
    buf = io.BytesIO()
    wb.save(buf)
    audit(db, request, a.user, "mm.indent_summary_exported", db.get(Organization, a.org), new={"rows": len(rows)})
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="Indent_Summary_{datetime.now():%Y%m%d_%H%M}.xlsx"'})


@router.get("/timeline")
def timeline(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Timeline and MIS: per project the milestone sequence with planned / actual dates and delay, plus totals."""
    mps = visible_projects(db, a)
    ctx = Ctx(db, a, mps)
    projects, by_stage = [], {}
    tot = {"projects": 0, "estimate_net": 0.0, "estimate_gross": 0.0, "final": 0.0, "frozen": 0, "overdue_projects": 0,
           "overdue_items": 0, "at_issued": 0, "order_net": 0.0, "savings": 0.0}
    for m in mps:
        r = row(ctx, m, full=True)
        if r["dropped"]:
            continue
        tot["projects"] += 1
        tot["estimate_net"] += r["estimate"]["net"] or 0
        tot["estimate_gross"] += r["estimate"]["gross"] or 0
        if r["estimate"]["frozen"]:
            tot["frozen"] += 1
            tot["final"] += r["estimate"]["final"] or 0
        tot["overdue_items"] += r["overdue"]
        tot["overdue_projects"] += 1 if r["overdue"] else 0
        tot["at_issued"] += 1 if r["at_issued"] else 0
        tot["order_net"] += r["order_net"] or 0
        tot["savings"] += r["savings"] or 0
        key = "A/T issued" if r["at_issued"] else r["current_stage"]
        by_stage[key] = by_stage.get(key, 0) + 1
        projects.append({k: r[k] for k in ("project_id", "sl_no", "indent_no", "name", "indenting_department", "dealing_officer", "project_type",
                                           "current_stage", "current_activity", "present_status", "overdue", "delay_days", "milestones_done",
                                           "milestones_total", "estimate", "at_status", "at_issued", "order_net", "savings", "last_change",
                                           "received_date")}
                        | {"items": [{"no": i["no"], "name": i["name"], "stage": s["label"], "kind": i["kind"], "planned": i["target"],
                                      "actual": i["actual"], "amount": i["amount"], "status": i["status"], "delay_days": i["delay_days"]}
                                     for s in r["stages"] for i in s["items"] if i["applicable"]]})
    return ok({"totals": {k: (round(v, 2) if isinstance(v, float) else v) for k, v in tot.items()},
               "byStage": [{"stage": k, "count": v} for k, v in sorted(by_stage.items(), key=lambda x: -x[1])], "projects": projects})


# ------------------------------------------------------------------ GST Master
class GstIn(Input):
    category: str = Field(min_length=1, max_length=80)
    rate: Decimal = Field(ge=0, le=100, max_digits=5, decimal_places=2)
    effective_from: date
    reason: str = Field(min_length=3, max_length=1000)


def gst_json(g: MmGstRate) -> dict:
    return {"id": g.id, "category": g.category, "rate": F(g.rate), "effective_from": iso(g.effective_from), "reason": g.reason,
            "is_active": g.is_active, "created_by": g.created_by, "created_at": iso(g.created_at), "withdrawn_by": g.withdrawn_by,
            "withdrawn_at": iso(g.withdrawn_at)}


@router.get("/gst")
def gst(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    rows = gst_rows(db, a.org)
    return ok({"rows": [gst_json(g) for g in rows], "current": gst_categories(rows, a.today), "canEdit": can_authorise(a)})


@router.post("/gst", status_code=201)
def add_gst(body: GstIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """New category or a revised rate (kept with its reason and effective date; earlier rates stay)."""
    if not can_authorise(a):
        raise HTTPException(403, "Only an authoriser (Admin or 'Approve estimate revisions') can revise the GST Master")
    g = MmGstRate(organization_id=a.org, category=body.category.strip(), rate=body.rate, effective_from=body.effective_from,
                  reason=body.reason.strip(), is_active=True, created_at=now(), created_by=a.name)
    db.add(g)
    db.flush()
    audit(db, request, a.user, "mm.gst_rate_added", g, new=gst_json(g))
    return ok(gst_json(g), f"GST {g.category}: {g.rate}% from {g.effective_from:%d-%m-%Y} saved")


@router.post("/gst/{gid}/withdraw")
def withdraw_gst(gid: str, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not can_authorise(a):
        raise HTTPException(403, "Only an authoriser can revise the GST Master")
    g = db.get(MmGstRate, gid)
    if not g or g.organization_id != a.org:
        raise HTTPException(404, "GST entry not found")
    if not g.is_active:
        raise HTTPException(400, "Already withdrawn")
    g.is_active, g.withdrawn_at, g.withdrawn_by = False, now(), a.name
    if gst_rate(gst_rows(db, a.org), g.category, a.today) is None and db.scalar(
            select(MmProject.project_id).where(MmProject.organization_id == a.org, MmProject.gst_category == g.category).limit(1)):
        raise HTTPException(409, f"Projects use the GST category '{g.category}': it must keep a rate in effect")
    db.flush()
    audit(db, request, a.user, "mm.gst_rate_withdrawn", g, new=gst_json(g))
    return ok(gst_json(g), "GST entry withdrawn")


# ------------------------------------------------------------------ Vendor Master
class VendorIn(Input):
    name: str = Field(min_length=2, max_length=200)
    gstin: str | None = Field(default=None, max_length=15)
    msme: Literal["Yes", "No"] = "No"
    msme_no: str | None = Field(default=None, max_length=40)
    contact_person: str | None = Field(default=None, max_length=120)
    mobile: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254)
    address: str | None = Field(default=None, max_length=2000)
    is_active: bool = True

    @field_validator("gstin")
    @classmethod
    def gstin_format(cls, v):
        import re
        v = (v or "").strip().upper() or None
        if v and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]", v):
            raise ValueError("GSTIN must be 15 characters, e.g. 21AAACS1234A1Z5")
        return v


def vendor_json(v: MmVendor) -> dict:
    return {"id": v.id, "name": v.name, "gstin": v.gstin, "msme": v.msme, "msme_no": v.msme_no, "contact_person": v.contact_person,
            "mobile": v.mobile, "email": v.email, "address": v.address, "is_active": v.is_active,
            "updated_by": v.updated_by, "updated_at": iso(v.updated_at)}


def _can_vendors(a: MmAccess):
    if not (a.admin or can_register(a) or can_stage(a)):
        raise HTTPException(403, "Your role cannot maintain the Vendor Master")


@router.get("/vendors")
def vendors(a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    return ok([vendor_json(v) for v in db.scalars(select(MmVendor).where(MmVendor.organization_id == a.org).order_by(MmVendor.name))])


def _vendor_dup(db, a, name: str, vid: str | None):
    d = db.scalar(select(MmVendor.id).where(MmVendor.organization_id == a.org, func.lower(MmVendor.name) == name.lower()))
    if d and d != vid:
        raise HTTPException(409, f"Vendor '{name}' already exists")


@router.post("/vendors", status_code=201)
def add_vendor(body: VendorIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    _can_vendors(a)
    _vendor_dup(db, a, body.name.strip(), None)
    v = MmVendor(organization_id=a.org, created_at=now(), created_by=a.name, updated_at=now(), updated_by=a.name,
                 **{**body.model_dump(), "name": body.name.strip()})
    db.add(v)
    db.flush()
    audit(db, request, a.user, "mm.vendor_added", v, new={"name": v.name})
    return ok(vendor_json(v), f"Vendor {v.name} added")


@router.put("/vendors/{vid}")
def edit_vendor(vid: str, body: VendorIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    _can_vendors(a)
    v = db.get(MmVendor, vid)
    if not v or v.organization_id != a.org:
        raise HTTPException(404, "Vendor not found")
    _vendor_dup(db, a, body.name.strip(), vid)
    for k, val in {**body.model_dump(), "name": body.name.strip()}.items():
        setattr(v, k, val)
    v.updated_at, v.updated_by = now(), a.name
    # A/T records show the vendor's current name.
    for r in db.scalars(select(MmAtRecord).where(MmAtRecord.vendor_id == vid)):
        r.contractor, r.msme = v.name, v.msme
    db.flush()
    audit(db, request, a.user, "mm.vendor_updated", v, new={"name": v.name})
    return ok(vendor_json(v), f"Vendor {v.name} saved")
