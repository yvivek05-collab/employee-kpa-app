"""Project Monitoring, stage 3: S-Curve Planning, Daily Progress Report, Physical Progress Summary.
Follows the draft's routers/scurve.py: Original Plan seeded from Appendix-2 (or the latest earlier plan),
revisions copying the source with base fields locked for non-admins, Save Draft (hard rules) →
Validate (completeness) → Publish (locks, becomes the FY's active plan), Admin-only delete,
DPR against the active published plan with backdating and FY entry controls."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, field_validator
from sqlalchemy import select, func
from app.api.v1.auth import ok
from app.api.v1.monitoring import Access, access, display_access, get_pair, pairs_for, settings_of, fy_open_check, iso, require_monitorable
from app.db.session import get_db
from app.models import (
    PmAppendixActivity, PmCapexActual, PmContract, PmDprActual, PmDprEntry, PmDprManpower, PmExpertOpinion, PmPlanActivity, PmScurvePlan,
)
from app.schemas.foundation import Input
from app.services.audit import record
from app.services import monitoring_rules as R
from app.services.monitoring_progress import active_plan_ids, months_of, plan_stats

router = APIRouter(prefix="/monitoring", tags=["Project Monitoring – planning"])
BASE_FIELDS = ("grp", "name", "uom", "scope_qty", "weight", "start", "finish")
f = lambda v: float(v or 0)  # noqa: E731
D = lambda v: Decimal(str(round(v, 4))) if v is not None else None  # noqa: E731


class PlanCreateIn(Input):
    fy: str = Field(pattern=r"^\d{4}-\d{2}$")
    kind: Literal["original", "revision"]
    source_plan_id: str | None = None


class ActivityIn(Input):
    id: str | None = None
    grp: str = Field(default="", max_length=120)
    name: str = Field(min_length=1, max_length=160)
    uom: str = Field(default="", max_length=30)
    scope_qty: float = Field(ge=0)
    weight: float = Field(ge=0, le=100)
    actual_till_last_fy: float = Field(ge=0, default=0)
    start: date | None = None
    finish: date | None = None
    expected_finish: date | None = None
    months: list[float] = Field(min_length=12, max_length=12)
    future_months: dict[str, float] | None = None

    @field_validator("future_months")
    @classmethod
    def check_future_months(cls, values):
        import math, re
        if values is None:
            return values
        if len(values) > 1200:
            raise ValueError("Too many future months")
        for key, value in values.items():
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", key) or not math.isfinite(value) or value < 0:
                raise ValueError("Future months must be valid YYYY-MM values with non-negative quantities")
        return values


class PlanSaveIn(Input):
    activities: list[ActivityIn]


def plan_json(p: PmScurvePlan) -> dict:
    return {"id": p.id, "project_id": p.project_id, "fy": p.fy, "version": p.version, "name": p.name, "status": p.status,
            "active": p.active, "source_plan_id": p.source_plan_id, "created_by": p.created_by,
            "created_at": p.created_at.isoformat() if p.created_at else None, "published_by": p.published_by,
            "published_at": p.published_at.isoformat() if p.published_at else None}


def plan_row(db, a: Access, plan_id):
    plan = db.get(PmScurvePlan, plan_id)
    if not plan:
        raise HTTPException(404, "Plan not found")
    p, pm = get_pair(db, a, plan.project_id)
    return plan, p, pm


def allowed_months(fy: str, start, finish, expected) -> list[bool]:
    if not start or not (finish or expected):
        return [False] * 12
    end = max(d for d in (finish, expected) if d is not None)
    return [not (R.fy_month_end(fy, m) < start or R.fy_month_start(fy, m) > end) for m in range(12)]


def act_dict(a: PmPlanActivity) -> dict:
    return {"id": a.id, "grp": a.grp, "name": a.name, "uom": a.uom, "scope_qty": f(a.scope_qty), "weight": f(a.weight),
            "actual_till_last_fy": f(a.actual_till_last_fy), "start": a.start, "finish": a.finish,
            "expected_finish": a.expected_finish, "sort": a.sort, "appendix_id": a.appendix_id,
            "base_locked": a.base_locked, "lineage": a.lineage, "months": months_of(a), "future_months": dict(a.future_months or {})}


def load_activities(db, plan_id) -> list[dict]:
    return [act_dict(a) for a in db.scalars(select(PmPlanActivity).where(PmPlanActivity.plan_id == plan_id).order_by(PmPlanActivity.sort))]


def committed_actuals(db, plan: PmScurvePlan) -> dict[str, float]:
    """DPR actuals in the plan FY, per activity lineage."""
    lin = func.coalesce(PmPlanActivity.lineage, PmPlanActivity.id)
    q = (select(lin, func.sum(PmDprActual.qty)).join(PmDprEntry, PmDprEntry.id == PmDprActual.entry_id)
         .join(PmPlanActivity, PmPlanActivity.id == PmDprActual.activity_id)
         .where(PmDprEntry.project_id == plan.project_id, PmDprEntry.on_date.between(R.fy_start(plan.fy), R.fy_end(plan.fy)))
         .group_by(lin))
    return {k: f(v) for k, v in db.execute(q)}


def issues_for(fy: str, acts: list[dict], committed: dict[str, float], strict: bool) -> list[str]:
    """Hard rules (always) + completeness rules (strict, for Validate / Publish)."""
    out = []
    total = round(sum(a["weight"] for a in acts), 4)
    if not acts:
        out.append("The plan has no activities")
    elif abs(total - 100) > 0.01:
        out.append(f"Weightage must total 100% (now {total:g}%)")
    for i, a in enumerate(acts, start=1):
        label = f"Row {i} ({a['name']})"
        s, fin, e = a.get("start"), a.get("finish"), a.get("expected_finish")
        if s and fin and fin < s:
            out.append(f"{label}: finish is before start")
        if e and fin and e < fin:
            out.append(f"{label}: expected finish is before finish")
        allowed = allowed_months(fy, s, fin, e)
        planned = sum(a["months"]) + sum((a.get("future_months") or {}).values())
        if strict and any(q > 0 and not allowed[m] for m, q in enumerate(a["months"])):
            out.append(f"{label}: quantities planned in months outside the activity period")
        if a["actual_till_last_fy"] + planned > a["scope_qty"] + 1e-9:
            out.append(f"{label}: actual till last FY + planned ({a['actual_till_last_fy'] + planned:g}) exceeds scope ({a['scope_qty']:g})")
        com = committed.get(a.get("lineage") or a.get("id") or "", 0.0)
        if a["actual_till_last_fy"] + com > a["scope_qty"] + 1e-9:
            out.append(f"{label}: scope cannot be below committed actual ({a['actual_till_last_fy'] + com:g})")
        if strict:
            if not a["uom"]:
                out.append(f"{label}: UOM is missing")
            if a["scope_qty"] <= 0:
                out.append(f"{label}: scope quantity is missing")
            if not s or not fin:
                out.append(f"{label}: start and finish dates are required")
            balance = a["scope_qty"] - a["actual_till_last_fy"]
            if balance > 1e-9 and planned <= 0 and any(allowed):
                out.append(f"{label}: no month-wise quantities planned for the balance scope")
    return out


def plan_payload(db, a: Access, plan: PmScurvePlan, p, pm) -> dict:
    acts = load_activities(db, plan.id)
    stats = plan_stats(db, [plan.id], a.today)[plan.id]
    by_id = {x["id"]: x for x in stats["activities"]}
    committed = committed_actuals(db, plan)
    future_actuals: dict[str, dict[str, float]] = {}
    lineages = {x["lineage"] or x["id"] for x in acts}
    if lineages:
        lin = func.coalesce(PmPlanActivity.lineage, PmPlanActivity.id)
        q = (select(lin, PmDprEntry.on_date, PmDprActual.qty)
             .join(PmDprEntry, PmDprEntry.id == PmDprActual.entry_id)
             .join(PmPlanActivity, PmPlanActivity.id == PmDprActual.activity_id)
             .where(PmDprEntry.project_id == plan.project_id, PmDprEntry.on_date > R.fy_end(plan.fy), lin.in_(lineages)))
        for lineage, on_date, qty in db.execute(q):
            month = on_date.strftime("%Y-%m")
            by_month = future_actuals.setdefault(lineage, {})
            by_month[month] = round(by_month.get(month, 0.0) + f(qty), 4)
    issues = issues_for(plan.fy, acts, committed, strict=True)
    editable = a.can_on(p.id, "scurve", "edit") and (plan.status == "draft" or a.admin)
    for x in acts:
        s = by_id.get(x["id"], {})
        x.update({"future_actuals": future_actuals.get(x["lineage"] or x["id"], {}), "actual_months": s.get("actual_months", [0.0] * 12), "actual_fy": s.get("actual_fy", 0.0),
                  "cum_actual": s.get("cum_actual", 0.0), "pct_actual": s.get("pct_actual", 0.0),
                  "pct_planned": s.get("pct_planned", 0.0), "committed": committed.get(x["lineage"] or x["id"], 0.0),
                  "allowed": allowed_months(plan.fy, x["start"], x["finish"], x["expected_finish"]),
                  "base_editable": editable,  # authorised users may modify Appendix-II / copied activities (2026-11-19)
                  "start": iso(x["start"]), "finish": iso(x["finish"]), "expected_finish": iso(x["expected_finish"] or x["finish"])})
    return {"plan": plan_json(plan), "project": {"id": p.id, "code": pm.business_no, "name": p.name},
            "activities": acts, "months": [R.fy_month_label(plan.fy, m) for m in range(12)],
            "monthly": stats["monthly"], "planned": stats["planned"], "actual": stats["actual"],
            "issues": issues, "planningIncomplete": bool(issues), "canEdit": editable,
            "canEditExpectedFinish": editable and (a.admin or bool(a.employee_id and a.employee_id == p.manager_id)),
            "canEditActualTillLastFy": editable and a.admin, "canPublish": editable, "canDelete": a.admin}


def prior_progress(db, a: Access, pid: str, fy: str) -> dict[str, float]:
    """Cumulative actual per appendix_id (or name) from the previous FY's active plan."""
    prev = R.prev_fy(fy)
    ap = active_plan_ids(db, prev, [pid])
    if pid not in ap:
        return {}
    stats = plan_stats(db, [ap[pid]], R.fy_end(prev))[ap[pid]]
    return {x["appendix_id"] or x["name"]: x["cum_actual"] for x in stats["activities"]}


# ------------------------------------------------------------------ S-Curve plans
@router.get("/projects/{pid}/scurve")
def list_plans(pid: str, fy: str | None = None, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    get_pair(db, a, pid)
    a.need("scurve", "view")
    fy = fy or R.fy_short(a.today)
    plans = list(db.scalars(select(PmScurvePlan).where(PmScurvePlan.project_id == pid, PmScurvePlan.fy == fy).order_by(PmScurvePlan.version)))
    fys = sorted(set(db.scalars(select(PmScurvePlan.fy).where(PmScurvePlan.project_id == pid))) | {fy, R.fy_short(a.today)})
    return ok({"fy": fy, "fys": fys, "plans": [plan_json(x) for x in plans], "canCreate": a.can_on(pid, "scurve", "create"),
               "hasAppendix": db.scalar(select(PmAppendixActivity.id).where(PmAppendixActivity.project_id == pid).limit(1)) is not None})


def new_activity(plan_id, s: dict, sort: int, base_locked=False) -> PmPlanActivity:
    import uuid
    aid = str(uuid.uuid4())
    return PmPlanActivity(id=aid, plan_id=plan_id, grp=s["grp"], name=s["name"], uom=s["uom"], scope_qty=D(s["scope_qty"]),
                          weight=D(s["weight"]), actual_till_last_fy=D(s.get("atl", s.get("actual_till_last_fy", 0))),
                          start=s["start"], finish=s["finish"], expected_finish=s.get("expected_finish") or s.get("finish"), sort=sort,
                          appendix_id=s.get("appendix_id"), base_locked=base_locked, lineage=s.get("lineage") or aid,
                          months=[round(float(x or 0), 4) for x in s.get("months", [0.0] * 12)],
                          future_months=dict(s.get("future_months") or {}))


@router.post("/projects/{pid}/scurve", status_code=201)
def create_plan(pid: str, body: PlanCreateIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, pm = require_monitorable(db, a, pid)
    a.need_on(pid, "scurve", "create")
    fy_open_check(db, a, body.fy)
    existing = list(db.scalars(select(PmScurvePlan).where(PmScurvePlan.project_id == pid, PmScurvePlan.fy == body.fy).order_by(PmScurvePlan.version)))
    if body.kind == "original":
        if existing:
            raise HTTPException(409, "An Original Plan already exists for this FY – create a revision instead")
        plan = PmScurvePlan(project_id=pid, fy=body.fy, version=0, name="Original Plan", status="draft", created_by=a.name)
        db.add(plan)
        db.flush()
        prior = prior_progress(db, a, pid, body.fy)
        appendix = list(db.scalars(select(PmAppendixActivity).where(PmAppendixActivity.project_id == pid).order_by(PmAppendixActivity.sort)))
        if appendix:
            from app.api.v1.monitoring_execution import appendix_hierarchy, appendix_model_rows
            calculated, _, _ = appendix_hierarchy(appendix_model_rows(appendix), p.start_date, pm.appendix_month_origin, strict_dates=False)
            seeds = [{"grp": x.grp, "name": x.name, "uom": x.uom, "scope_qty": f(x.scope_qty), "weight": f(x.weight),
                      "start": x.start, "finish": x.finish,
                      "appendix_id": x.id, "atl": round(prior.get(x.id, prior.get(x.name, 0.0)), 3)} for x in calculated]
            source = "Appendix-2"
        else:  # fall back to the latest earlier plan's activity structure
            last = db.scalar(select(PmScurvePlan).where(PmScurvePlan.project_id == pid, PmScurvePlan.fy < body.fy)
                             .order_by(PmScurvePlan.fy.desc(), PmScurvePlan.active.desc(), PmScurvePlan.version.desc()).limit(1))
            seeds = [{**x, "lineage": None, "expected_finish": None, "months": [0.0] * 12, "future_months": {},
                      "atl": round(prior.get(x["appendix_id"] or x["name"], 0.0), 3)} for x in (load_activities(db, last.id) if last else [])]
            source = "the latest earlier plan"
        for i, s in enumerate(seeds):
            db.add(new_activity(plan.id, s, i))
        db.flush()
        record(db, request, a.user, "monitoring.plan_created", p, new={"fy": body.fy, "plan": "Original Plan", "activities": len(seeds), "from": source})
    else:
        if not existing:
            raise HTTPException(409, "Create the Original Plan for this FY first")
        src_id = body.source_plan_id or next((x.id for x in existing if x.active), existing[-1].id)
        src = next((x for x in existing if x.id == src_id), None)
        if not src:
            raise HTTPException(422, "Source plan must belong to the same project and FY")
        version = max(x.version for x in existing) + 1
        plan = PmScurvePlan(project_id=pid, fy=body.fy, version=version, name=f"Revision-{version}", status="draft",
                            source_plan_id=src_id, created_by=a.name)
        db.add(plan)
        db.flush()
        for x in load_activities(db, src_id):
            db.add(new_activity(plan.id, {**x, "lineage": x["lineage"] or x["id"]}, x["sort"], base_locked=True))
        db.flush()
        record(db, request, a.user, "monitoring.plan_created", p, new={"fy": body.fy, "plan": plan.name, "from": src.name})
    return ok(plan_payload(db, a, plan, p, pm), "Original Plan created" if body.kind == "original" else "Revision created")


@router.get("/scurve/plans/{plan_id}")
def get_plan(plan_id: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("scurve", "view")
    plan, p, pm = plan_row(db, a, plan_id)
    return ok(plan_payload(db, a, plan, p, pm))


@router.put("/scurve/plans/{plan_id}")
def save_draft(plan_id: str, body: PlanSaveIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Save Draft: stores the editable plan (hard rules checked, not published)."""
    plan, p, pm = plan_row(db, a, plan_id)
    a.need_on(p.id, "scurve", "edit")
    fy_open_check(db, a, plan.fy)
    if plan.status != "draft" and not a.admin:
        raise HTTPException(403, "This plan is published and locked (Admin override only)")
    current = {x.id: x for x in db.scalars(select(PmPlanActivity).where(PmPlanActivity.plan_id == plan_id))}
    acts = []
    for i, x in enumerate(body.activities):
        d = x.model_dump()
        old = current.get(x.id) if x.id else None
        if x.id and not old:
            raise HTTPException(422, f"Row {i + 1}: activity does not belong to this plan")
        if False and old and old.base_locked:  # lock lifted 2026-11-19: authorised users modify activities
            od = act_dict(old)
            for fld in BASE_FIELDS:
                ov, nv = od[fld], d[fld]
                same = abs(float(ov or 0) - float(nv or 0)) < 1e-9 if isinstance(nv, float) else (ov or None) == (nv or None) or str(ov or "") == str(nv or "")
                if not same:
                    raise HTTPException(403, f"Row {i + 1} ({old.name}): base fields of a copied plan are locked for non-admin users")
        if d["future_months"] is None:
            d["future_months"] = dict(old.future_months or {}) if old else {}
        for month in d["future_months"]:
            if month <= R.fy_end(plan.fy).strftime("%Y-%m"):
                raise HTTPException(422, f"Row {i + 1}: future allocation {month} must be after the plan financial year")
        old_future = dict(old.future_months or {}) if old else {}
        current_allowed = allowed_months(plan.fy, d["start"], d["finish"], d["expected_finish"])
        old_months = months_of(old) if old else [0.0] * 12
        for month_index, quantity in enumerate(d["months"]):
            if not current_allowed[month_index] and quantity > old_months[month_index] + 1e-9:
                raise HTTPException(422, f"Row {i + 1}: cannot increase planning outside the activity period")
        end = d["expected_finish"] or d["finish"]
        for month, quantity in d["future_months"].items():
            if quantity > float(old_future.get(month, 0)) and (not end or month > end.strftime("%Y-%m") or (d["start"] and month < d["start"].strftime("%Y-%m"))):
                raise HTTPException(422, f"Row {i + 1}: {month} is outside the activity period")
        can_edit_expected = a.admin or bool(a.employee_id and a.employee_id == p.manager_id)
        previous_expected = (old.expected_finish or old.finish) if old else d["finish"]
        if not can_edit_expected and d["expected_finish"] != previous_expected:
            raise HTTPException(403, "Only the Project Manager or Admin can change the expected finish date")
        d["expected_finish"] = d["expected_finish"] or d["finish"]
        if not a.admin:
            d["actual_till_last_fy"] = f(old.actual_till_last_fy) if old else 0.0
        d["lineage"] = old.lineage if old else None
        acts.append(d)
    if False:  # copied activities may be removed by authorised users (2026-11-19)
        kept = {x.id for x in body.activities}
        for aid, old in current.items():
            if old.base_locked and aid not in kept:
                raise HTTPException(403, f"'{old.name}' comes from the source plan and cannot be removed by non-admin users")
    hard = issues_for(plan.fy, acts, committed_actuals(db, plan), strict=False)
    if hard:
        raise HTTPException(422, "Plan not saved: " + "; ".join(hard))
    keep = {x["id"] for x in acts if x["id"]}
    for aid, row in current.items():
        if aid not in keep:
            db.delete(row)
    db.flush()
    for i, x in enumerate(acts):
        row = current.get(x["id"]) if x["id"] else None
        if not row:
            db.add(new_activity(plan_id, x, i))
            continue
        row.grp, row.name, row.uom = x["grp"].strip(), x["name"].strip(), x["uom"].strip()
        row.scope_qty, row.weight, row.actual_till_last_fy = D(x["scope_qty"]), D(x["weight"]), D(x["actual_till_last_fy"])
        row.start, row.finish, row.expected_finish, row.sort = x["start"], x["finish"], x["expected_finish"], i
        row.months = [round(float(q or 0), 4) for q in x["months"]]
        row.future_months = {k: round(float(v), 4) for k, v in x["future_months"].items() if v}
    plan.updated_at = datetime.now(timezone.utc)
    db.flush()
    record(db, request, a.user, "monitoring.plan_saved", p, new={"fy": plan.fy, "plan": plan.name, "activities": len(acts)})
    return ok(plan_payload(db, a, plan, p, pm), "Draft saved")


@router.post("/scurve/plans/{plan_id}/validate")
def validate_plan(plan_id: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("scurve", "view")
    plan, p, pm = plan_row(db, a, plan_id)
    issues = issues_for(plan.fy, load_activities(db, plan_id), committed_actuals(db, plan), strict=True)
    return ok({"ok": not issues, "issues": issues}, "Plan is valid and ready to publish" if not issues else f"{len(issues)} issue(s) found")


@router.post("/scurve/plans/{plan_id}/publish")
def publish_plan(plan_id: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Publish: validates, locks the plan and makes it the active plan for its FY."""
    plan, p, pm = plan_row(db, a, plan_id)
    a.need_on(p.id, "scurve", "edit")
    fy_open_check(db, a, plan.fy)
    issues = issues_for(plan.fy, load_activities(db, plan_id), committed_actuals(db, plan), strict=True)
    if issues:
        raise HTTPException(422, "Planning incomplete – fix the issues before publishing: " + "; ".join(issues[:8]))
    for other in db.scalars(select(PmScurvePlan).where(PmScurvePlan.project_id == plan.project_id, PmScurvePlan.fy == plan.fy)):
        other.active = False
    db.flush()
    plan.status, plan.active, plan.published_by, plan.published_at = "published", True, a.name, datetime.now(timezone.utc)
    db.flush()
    record(db, request, a.user, "monitoring.plan_published", p, new={"fy": plan.fy, "plan": plan.name})
    return ok(plan_payload(db, a, plan, p, pm), "Plan published and active")


@router.delete("/scurve/plans/{plan_id}")
def delete_plan(plan_id: str, request: Request, confirm: str = Query(...), a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Admin only. Removes the plan, its activities and the actuals recorded against them."""
    plan, p, pm = plan_row(db, a, plan_id)
    if not a.admin:
        raise HTTPException(403, "Only an administrator can delete S-Curve plans")
    if confirm != plan.name:
        raise HTTPException(422, "Type the plan name to confirm deletion")
    n_act = db.scalar(select(func.count()).select_from(PmDprActual).join(PmPlanActivity, PmPlanActivity.id == PmDprActual.activity_id)
                      .where(PmPlanActivity.plan_id == plan_id)) or 0
    name, fy = plan.name, plan.fy
    db.delete(plan)
    db.flush()
    # DPR entries left with neither actuals nor manpower are removed as well.
    for e in db.scalars(select(PmDprEntry).where(PmDprEntry.project_id == p.id)):
        if not db.scalar(select(PmDprActual.entry_id).where(PmDprActual.entry_id == e.id).limit(1)) and \
                not db.scalar(select(PmDprManpower.id).where(PmDprManpower.entry_id == e.id).limit(1)):
            db.delete(e)
    db.flush()
    record(db, request, a.user, "monitoring.plan_deleted", p, old={"fy": fy, "plan": name, "actuals_removed": n_act})
    return ok({"ok": True, "actualsRemoved": n_act}, "Plan deleted")


@router.post("/scurve/plans/{plan_id}/appendix-sync")
def sync_from_appendix(plan_id: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Draft plan: bring in Appendix-II activities and their start / finish dates (contract Appendix-II is the
    planning reference). Activities already linked to an Appendix-II row get its current dates; missing ones are
    added; activities added by users are kept. Month-wise quantities are not touched."""
    plan, p, pm = plan_row(db, a, plan_id)
    a.need_on(p.id, "scurve", "edit")
    fy_open_check(db, a, plan.fy)
    if plan.status != "draft" and not a.admin:
        raise HTTPException(403, "This plan is published and locked (Admin override only)")
    appendix = list(db.scalars(select(PmAppendixActivity).where(PmAppendixActivity.project_id == p.id).order_by(PmAppendixActivity.sort)))
    if not appendix:
        raise HTTPException(409, "No Appendix-II activities are recorded for this project (Contract Details & Appendix-2)")
    from app.api.v1.monitoring_execution import appendix_hierarchy, appendix_model_rows
    appendix, _, _ = appendix_hierarchy(appendix_model_rows(appendix), p.start_date, pm.appendix_month_origin, strict_dates=False)
    current = list(db.scalars(select(PmPlanActivity).where(PmPlanActivity.plan_id == plan_id).order_by(PmPlanActivity.sort)))
    by_app = {x.appendix_id: x for x in current if x.appendix_id}
    updated = added = 0
    sort = max((x.sort for x in current), default=-1) + 1
    for r in appendix:
        row = by_app.get(r.id)
        if row:
            if (row.start, row.finish) != (r.start, r.finish):
                row.start, row.finish = r.start, r.finish
                updated += 1
            continue
        db.add(new_activity(plan_id, {"grp": r.grp, "name": r.name, "uom": r.uom, "scope_qty": f(r.scope_qty), "weight": f(r.weight),
                                      "start": r.start, "finish": r.finish, "appendix_id": r.id}, sort))
        sort += 1
        added += 1
    plan.updated_at = datetime.now(timezone.utc)
    db.flush()
    record(db, request, a.user, "monitoring.plan_appendix_sync", p, new={"fy": plan.fy, "plan": plan.name, "added": added, "dates_updated": updated})
    return ok(plan_payload(db, a, plan, p, pm), f"Appendix-II applied: {added} activit{'y' if added == 1 else 'ies'} added, {updated} date(s) updated")


def activity_progress_report(summary, project_id=None, activity_id=None):
    periods = ("opening", "monthPlan", "monthActual", "fyPlan", "fyActual", "cumulativePlan", "cumulativeActual")
    headings = [[{"t": label, "rs": 2} for label in ("Project Name / Activity", "Scope", "UOM")] +
                [{"t": "Till Last Financial Year"}] +
                [{"t": label, "cs": 2} for label in ("For the Month", "Current Financial Year", "Cumulative Till Date")],
                [{"t": label} for label in ("Actual", "Plan", "Actual", "Plan", "Actual", "Plan", "Actual")]]
    tables = []
    for project in summary["projects"]:
        if project_id and project["id"] != project_id:
            continue
        rows = []
        for activity in project["activities"]:
            if activity_id and activity["id"] != activity_id:
                continue
            scope = activity["scope"]
            name = " - ".join(filter(None, (activity["group"], activity["name"])))
            values = [activity[key] for key in periods]
            rows.append({"c": [name, scope, activity["uom"] or "—", *values]})
            percentages = [f"{v / scope * 100:.2f}%" if scope and v is not None else "—" for v in values]
            rows.append({"c": ["", "", "%", *percentages]})
        if rows:
            tables.append({"title": project["name"], "head": headings, "rows": rows,
                           "cols": [{"w": 34}, {"fmt": "num"}, {"w": 7}] + [{"fmt": "num"} for _ in periods]})
    if not tables:
        raise HTTPException(404, "No activity progress for this selection")
    return {"title": "Activity-group progress", "subtitle": [f"FY {summary['fy']} · {summary['reportMonth'] or 'Financial year has not started'}",
            "Percentages are quantities divided by activity scope."], "tables": tables, "page_per_table": True}


@router.get("/progress/activity-groups/export")
def export_activity_progress(fy: str, format: Literal["pdf", "docx"], project_id: str | None = None,
                             activity_id: str | None = None, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from fastapi.responses import Response
    from app.services.report_export import to_pdf, to_docx
    report = activity_progress_report(progress_summary(fy, a, db)["data"], project_id, activity_id)
    render, mime = (to_pdf, "application/pdf") if format == "pdf" else (
        to_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    return Response(render(report), media_type=mime,
                    headers={"Content-Disposition": f'attachment; filename="activity-progress.{format}"'})


@router.get("/progress/summary/export")
def export_progress_summary(project_id: str, fy: str, format: Literal["pdf", "docx"], activity_id: str | None = None,
                            a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Export a project's saved progress curve, optionally for one activity."""
    from io import BytesIO
    from fastapi.responses import StreamingResponse
    from xml.sax.saxutils import escape
    result = progress_summary(fy, a, db)["data"]
    project = next((row for row in result["projects"] if row["id"] == project_id), None)
    if not project:
        raise HTTPException(404, "Project not found")
    activity = next((row for row in project["activities"] if row["id"] == activity_id), None) if activity_id else None
    if activity_id and not activity:
        raise HTTPException(404, "Activity not found in the active plan")
    curve = activity["monthly"] if activity else project["monthly"]
    if not curve:
        raise HTTPException(422, "No active plan for this project and financial year")
    title = f"{activity['group']} - {activity['name']}" if activity and activity["group"] else activity["name"] if activity else "Project progress"
    published = list(db.scalars(select(PmScurvePlan).where(PmScurvePlan.project_id == project_id, PmScurvePlan.fy == fy,
                                                          PmScurvePlan.status == "published").order_by(PmScurvePlan.version)))
    history = plan_stats(db, [plan.id for plan in published], a.today)
    active_row = db.get(PmPlanActivity, activity_id) if activity_id else None
    selected_lineage = (active_row.lineage or active_row.id) if active_row else None
    plan_series = []
    for version in published:
        stats = history.get(version.id)
        if not stats:
            continue
        if activity:
            matching = next((item for item in stats["activities"] if (item["lineage"] or item["id"]) == selected_lineage), None)
            if not matching:
                continue
            total, scope, values = matching["actual_till_last_fy"], matching["scope_qty"], []
            for quantity in matching["months"]:
                total += quantity
                values.append(round(min(total / scope, 1) * 100, 2) if scope else 0)
        else:
            values = [point["plan"] for point in stats["monthly"]]
        plan_series.append((version.name, values))
    if not plan_series:
        plan_series = [(project.get("plan") or "Plan", [point["plan"] for point in curve])]
    current_index = R.month_index(a.today) if R.fy_start(fy) <= a.today <= R.fy_end(fy) else None
    current = curve[current_index] if current_index is not None else None
    from app.services.progress_export import progress_chart_image
    picture = progress_chart_image(curve, plan_series, current_index)
    output = BytesIO()
    def percent(value):
        return f"{value:.2f}%" if value is not None else "-"
    if format == "docx":
        from docx import Document
        from docx.enum.section import WD_ORIENT
        from docx.shared import Inches, Cm
        doc = Document()
        page = doc.sections[0]
        page.orientation = WD_ORIENT.LANDSCAPE
        page.page_width, page.page_height = Cm(29.7), Cm(21)
        page.left_margin = page.right_margin = Cm(1.2)
        page.top_margin = page.bottom_margin = Cm(1.2)
        doc.add_heading("Physical Progress Summary", 1)
        doc.add_paragraph(f"{project['name']} ({project['code']}) - FY {fy}")
        doc.add_heading(title, level=2)
        from PIL import Image
        with Image.open(picture) as chart_image:
            image_ratio = chart_image.height / chart_image.width
        picture.seek(0)
        doc.add_picture(picture, width=Inches(min(10.5, 5.0 / image_ratio)))
        if current is not None:
            doc.add_paragraph(f"Current month ({current['label']}): Planned {percent(current['plan'])} | Actual {percent(current['actual'])}")
        doc.save(output); media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Image as PdfImage, Spacer
        styles = getSampleStyleSheet()
        story = [Paragraph("Physical Progress Summary", styles["Title"]), Paragraph(escape(f"{project['name']} ({project['code']}) - FY {fy}"), styles["Normal"]),
                 Paragraph(escape(title), styles["Heading2"]), Spacer(1, 5)]
        from PIL import Image
        with Image.open(picture) as chart_image:
            ratio = chart_image.height / chart_image.width
        picture.seek(0)
        image_width = min(255 * mm, 140 * mm / ratio)
        story.append(PdfImage(picture, width=image_width, height=image_width * ratio))
        if current is not None:
            story.extend([Spacer(1, 8), Paragraph(escape(f"Current month ({current['label']}): Planned {percent(current['plan'])} | Actual {percent(current['actual'])}"), styles["Normal"])])
        SimpleDocTemplate(output, pagesize=landscape(A4), leftMargin=15*mm, rightMargin=15*mm, topMargin=10*mm, bottomMargin=10*mm).build(story)
        media = "application/pdf"
    output.seek(0)
    return StreamingResponse(output, media_type=media, headers={"Content-Disposition": f'attachment; filename="progress-{fy}.{format}"'})


# ------------------------------------------------------------------ Expert Opinion (per project, append-only)
class OpinionIn(Input):
    fy: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    expert: str = Field(default="", max_length=160)
    opinion: str = Field(min_length=3, max_length=8000)


def opinion_json(o: PmExpertOpinion) -> dict:
    return {"id": o.id, "fy": o.fy, "expert": o.expert, "opinion": o.opinion, "by": o.by_name,
            "at": o.created_at.isoformat() if o.created_at else None}


@router.get("/projects/{pid}/expert-opinions")
def expert_opinions(pid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    get_pair(db, a, pid)
    a.need("scurve", "view")
    rows = db.scalars(select(PmExpertOpinion).where(PmExpertOpinion.project_id == pid).order_by(PmExpertOpinion.created_at.desc()))
    return ok({"items": [opinion_json(o) for o in rows], "canAdd": a.can_on(pid, "scurve", "edit") or a.can_on(pid, "scurve", "approve")})


@router.post("/projects/{pid}/expert-opinions", status_code=201)
def add_expert_opinion(pid: str, body: OpinionIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, _ = get_pair(db, a, pid)
    if not (a.can_on(pid, "scurve", "edit") or a.can_on(pid, "scurve", "approve")):
        raise HTTPException(403, "Your role cannot record Expert Opinions for this project")
    o = PmExpertOpinion(organization_id=a.user.organization_id, project_id=pid, fy=body.fy, expert=body.expert.strip(),
                        opinion=body.opinion.strip(), by_id=a.user.id, by_name=a.name)
    db.add(o)
    db.flush()
    record(db, request, a.user, "monitoring.expert_opinion_added", p, new={"fy": body.fy, "expert": o.expert})
    return ok(opinion_json(o), "Expert Opinion recorded")


# ------------------------------------------------------------------ Daily Progress Report
class DprActualIn(Input):
    activity_id: str
    qty: float = Field(ge=0)
    details: str = Field(default="", max_length=500)


class ManpowerIn(Input):
    contractor: str = Field(min_length=1, max_length=120)
    category: str = Field(default="Contractor - Labour", max_length=30)
    count: int = Field(ge=0, le=100000)


class DprIn(Input):
    on: date
    remarks: str = Field(default="", max_length=4000)
    actuals: list[DprActualIn]
    manpower: list[ManpowerIn] = []


def active_plan_for(db, pid: str, on: date):
    return db.scalar(select(PmScurvePlan).where(PmScurvePlan.project_id == pid, PmScurvePlan.fy == R.fy_of(on),
                                                PmScurvePlan.active.is_(True), PmScurvePlan.status == "published"))


def dpr_view(db, a: Access, pid: str, on: date) -> dict:
    p, pm = get_pair(db, a, pid)
    st = settings_of(db, a.user.organization_id)
    plan = active_plan_for(db, pid, on)
    entry = db.scalar(select(PmDprEntry).where(PmDprEntry.project_id == pid, PmDprEntry.on_date == on))
    out = {"project": {"id": pid, "code": pm.business_no, "name": p.name, "stage": R.STAGES[pm.stage], "ongoing": pm.stage == R.ONGOING and not pm.dropped},
           "on": iso(on), "fy": R.fy_of(on), "plan": plan_json(plan) if plan else None, "activities": [], "entry": None,
           "backdateDays": int(st.dpr_backdate_days or 0), "admin": a.admin,
           "canEdit": a.has(R.code("dpr", "view")) and on <= a.today and (a.admin or on >= a.today - timedelta(days=int(st.dpr_backdate_days or 0))), "canDelete": a.can_on(pid, "dpr", "delete")}
    if plan:
        stats = plan_stats(db, [plan.id], on)[plan.id]
        mi = R.month_index(on)
        mine = {}
        if entry:
            mine = {r.activity_id: r for r in db.scalars(select(PmDprActual).where(PmDprActual.entry_id == entry.id))}
        for x in stats["activities"]:
            today_qty = f(mine[x["id"]].qty) if x["id"] in mine else 0.0
            # plan_stats includes every saved DPR, so "before" figures exclude this date's own entry
            out["activities"].append({"id": x["id"], "grp": x["grp"], "name": x["name"], "uom": x["uom"], "scope": x["scope_qty"],
                                      "weight": x["weight"], "atl": x["actual_till_last_fy"], "planMonth": x["months"][mi],
                                      "actualMonthBefore": round(x["actual_months"][mi] - today_qty, 4),
                                      "cumBefore": round(x["cum_actual"] - today_qty, 4), "qty": today_qty,
                                      "details": mine[x["id"]].details if x["id"] in mine else ""})
    if entry:
        out["entry"] = {"id": entry.id, "remarks": entry.remarks, "by": entry.by_name,
                        "manpower": [{"contractor": m.contractor, "category": R.manpower_category(m.category), "count": m.count}
                                     for m in db.scalars(select(PmDprManpower).where(PmDprManpower.entry_id == entry.id))]}
    used = set(db.scalars(select(PmDprManpower.contractor).join(PmDprEntry, PmDprEntry.id == PmDprManpower.entry_id).where(PmDprEntry.project_id == pid)))
    out["contractors"] = sorted(used | {c for c in db.scalars(select(PmContract.contractor).where(PmContract.project_id == pid)) if c})
    out["categories"] = R.MANPOWER_CATEGORIES
    return out


@router.get("/projects/{pid}/dpr")
def get_dpr(pid: str, on: date | None = None, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("dpr", "view")
    return ok(dpr_view(db, a, pid, on or a.today))


@router.put("/projects/{pid}/dpr")
def save_dpr(pid: str, body: DprIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, pm = require_monitorable(db, a, pid)
    entry = db.scalar(select(PmDprEntry).where(PmDprEntry.project_id == pid, PmDprEntry.on_date == body.on))
    # Access to the project is checked by require_monitorable; any user with DPR view
    # access may enter or correct that project's DPR within the configured window.
    a.need("dpr", "view")
    if pm.stage != R.ONGOING or pm.dropped:
        raise HTTPException(400, "Daily progress can be recorded only for ongoing projects")
    if body.on > a.today:
        raise HTTPException(422, "DPR date cannot be in the future")
    days = int(settings_of(db, a.user.organization_id).dpr_backdate_days or 0)
    if not a.admin and body.on < a.today - timedelta(days=days):
        raise HTTPException(403, f"Backdated entry beyond {days} day(s) is not allowed (Admin override only)")
    fy_open_check(db, a, R.fy_of(body.on))
    plan = active_plan_for(db, pid, body.on)
    if not plan:
        raise HTTPException(400, f"No active published S-Curve plan for FY {R.fy_of(body.on)} – publish a plan first")
    acts = {x.id: x for x in db.scalars(select(PmPlanActivity).where(PmPlanActivity.plan_id == plan.id))}
    cum = {x["id"]: x["cum_actual"] for x in plan_stats(db, [plan.id], a.today)[plan.id]["activities"]}
    old = {}
    if entry:
        old = {r.activity_id: f(r.qty) for r in db.scalars(select(PmDprActual).where(PmDprActual.entry_id == entry.id))}
    for r in body.actuals:
        x = acts.get(r.activity_id)
        if not x:
            raise HTTPException(422, "Actuals must refer to activities of the active plan")
        new_cum = cum.get(x.id, 0.0) - old.get(x.id, 0.0) + r.qty
        if new_cum > f(x.scope_qty) + 1e-9:
            raise HTTPException(422, f"{x.name}: cumulative actual {new_cum:g} {x.uom} would exceed scope {f(x.scope_qty):g}")
        if r.qty > 0 and not r.details.strip():
            raise HTTPException(422, f"{x.name}: enter the Area of Work for today's quantity")
    if entry:
        entry.remarks, entry.plan_id, entry.by_name = body.remarks.strip(), plan.id, a.name
        for model in (PmDprActual, PmDprManpower):
            for row in db.scalars(select(model).where(model.entry_id == entry.id)):
                db.delete(row)
        db.flush()
    else:
        entry = PmDprEntry(project_id=pid, plan_id=plan.id, on_date=body.on, remarks=body.remarks.strip(), by_name=a.name)
        db.add(entry)
        db.flush()
    for r in body.actuals:
        if r.qty or r.details.strip():
            db.add(PmDprActual(entry_id=entry.id, activity_id=r.activity_id, qty=D(r.qty), details=r.details.strip()))
    for m in body.manpower:
        if m.count:
            db.add(PmDprManpower(entry_id=entry.id, contractor=m.contractor.strip(), category=R.manpower_category(m.category), count=m.count))
    db.flush()
    record(db, request, a.user, "monitoring.dpr_saved", p, new={"on": body.on})
    return ok(dpr_view(db, a, pid, body.on), f"DPR for {body.on:%d-%b-%Y} saved")


@router.delete("/projects/{pid}/dpr")
def delete_dpr(pid: str, on: date, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, _ = get_pair(db, a, pid)
    a.need_on(pid, "dpr", "delete")
    entry = db.scalar(select(PmDprEntry).where(PmDprEntry.project_id == pid, PmDprEntry.on_date == on))
    if not entry:
        raise HTTPException(404, "No DPR entry on that date")
    db.delete(entry)
    db.flush()
    record(db, request, a.user, "monitoring.dpr_deleted", p, old={"on": on})
    return ok({"ok": True}, "DPR deleted")


@router.get("/projects/{pid}/dpr/summary")
def dpr_summary(pid: str, fy: str | None = None, month: int | None = Query(None, ge=0, le=11), a: Access = Depends(access), db=Depends(get_db, scope="function")):
    get_pair(db, a, pid)
    a.need("dpr", "view")
    fy = fy or R.fy_short(a.today)
    month = R.month_index(a.today) if month is None else month
    ap = active_plan_ids(db, fy, [pid])
    out = {"fy": fy, "month": month, "monthLabel": R.fy_month_label(fy, month), "daily": [], "monthly": [], "cumulative": [], "manpower": [], "plan": None}
    ms, me = R.fy_month_start(fy, month), R.fy_month_end(fy, month)
    for e in db.scalars(select(PmDprEntry).where(PmDprEntry.project_id == pid, PmDprEntry.on_date.between(ms, me)).order_by(PmDprEntry.on_date)):
        mp = db.scalar(select(func.coalesce(func.sum(PmDprManpower.count), 0)).where(PmDprManpower.entry_id == e.id))
        n = db.scalar(select(func.count()).select_from(PmDprActual).where(PmDprActual.entry_id == e.id))
        out["daily"].append({"date": iso(e.on_date), "by_name": e.by_name, "mp": int(mp or 0), "n": int(n or 0)})
    q = (select(PmDprManpower.contractor, PmDprManpower.category, func.sum(PmDprManpower.count), func.count(func.distinct(PmDprEntry.on_date)))
         .join(PmDprEntry, PmDprEntry.id == PmDprManpower.entry_id)
         .where(PmDprEntry.project_id == pid, PmDprEntry.on_date.between(ms, me))
         .group_by(PmDprManpower.contractor, PmDprManpower.category).order_by(func.sum(PmDprManpower.count).desc()))
    out["manpower"] = [{"contractor": c, "category": k, "total": int(t or 0), "days": int(d or 0)} for c, k, t, d in db.execute(q)]
    if pid in ap:
        stats = plan_stats(db, [ap[pid]], a.today)[ap[pid]]
        for x in stats["activities"]:
            out["monthly"].append({"name": x["name"], "grp": x["grp"], "uom": x["uom"], "plan": x["months"][month], "actual": x["actual_months"][month]})
            out["cumulative"].append({"name": x["name"], "grp": x["grp"], "uom": x["uom"], "scope": x["scope_qty"], "atl": x["actual_till_last_fy"],
                                      "planFy": x["planned_fy"], "actualFy": x["actual_fy"], "cum": x["cum_actual"], "pct": x["pct_actual"],
                                      "weight": x["weight"]})
        out["plan"] = {"name": stats["plan"].name, "planned": stats["planned"], "actual": stats["actual"], "monthlyCurve": stats["monthly"]}
    return ok(out)


# ------------------------------------------------------------------ Physical Progress Summary
@router.get("/progress/summary")
def progress_summary(fy: str | None = None, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("progress_summary", "view")
    return _progress_summary(fy, a, db)


@router.get("/display-unit/progress")
def display_unit_progress(a: Access = Depends(display_access), db=Depends(get_db, scope="function")):
    # The dedicated Digital account has no project assignments, but its display
    # must show the organisation's eligible projects just as an administrator's does.
    # This scope is limited to this read-only display endpoint.
    from app.services.auth import tv_only
    if tv_only(a.user) and (a.user.email or "").casefold() == "digital":
        a.all_projects = True
    return _progress_summary(None, a, db)


def _progress_summary(fy, a, db):
    fy = fy or R.fy_short(a.today)
    pairs = [(p, m) for p, m in pairs_for(db, a) if m.stage >= R.ONGOING and not m.dropped]
    from app.api.v1.monitoring import approval_map, gate_missing
    approval_values = approval_map(db, [p.id for p, _ in pairs])
    threshold = float(settings_of(db, a.user.organization_id).amr_threshold)
    pairs = [(p, m) for p, m in pairs if m.admin_released or not gate_missing(p, approval_values.get(p.id, {}), m, threshold)]
    ap = active_plan_ids(db, fy, [p.id for p, _ in pairs])
    stats = plan_stats(db, list(ap.values()), a.today)
    reporting_month = None if a.today < R.fy_start(fy) else R.month_index(min(a.today, R.fy_end(fy)))
    rows, groups = [], []
    daily_actuals = {}
    manpower_daily = {}
    contractor_daily = {}
    capex_actual = {}
    if reporting_month is not None and pairs:
        capex_query = (select(PmCapexActual.project_id, func.sum(PmCapexActual.amount))
                       .where(PmCapexActual.project_id.in_([p.id for p, _ in pairs]),
                              PmCapexActual.fy == fy, PmCapexActual.m <= reporting_month)
                       .group_by(PmCapexActual.project_id))
        capex_actual = {project_id: float(amount) for project_id, amount in db.execute(capex_query)}
    if reporting_month is not None and ap:
        month_start = R.fy_month_start(fy, reporting_month)
        month_end = min(R.fy_month_end(fy, reporting_month), a.today)
        lineage = func.coalesce(PmPlanActivity.lineage, PmPlanActivity.id)
        daily_query = (select(PmDprEntry.project_id, lineage, PmDprEntry.on_date, func.sum(PmDprActual.qty))
            .join(PmDprActual, PmDprActual.entry_id == PmDprEntry.id)
            .join(PmPlanActivity, PmPlanActivity.id == PmDprActual.activity_id)
            .where(PmDprEntry.project_id.in_(list(ap)), PmDprEntry.on_date.between(month_start, month_end))
            .group_by(PmDprEntry.project_id, lineage, PmDprEntry.on_date))
        for project_id, activity_lineage, day, quantity in db.execute(daily_query):
            daily_actuals[(project_id, activity_lineage, day.day)] = float(quantity or 0)
    if reporting_month is not None and pairs:
        first = R.fy_month_start(fy, reporting_month)
        last = min(R.fy_month_end(fy, reporting_month), a.today)
        manpower_query = (select(PmDprEntry.project_id, PmDprEntry.on_date, PmDprManpower.contractor, func.sum(PmDprManpower.count))
            .join(PmDprManpower, PmDprManpower.entry_id == PmDprEntry.id)
            .where(PmDprEntry.project_id.in_([p.id for p, _ in pairs]),
                   PmDprEntry.on_date.between(first, last), ~PmDprManpower.category.in_(["RSP - Executive", "RSP - Non Executive"]))
            .group_by(PmDprEntry.project_id, PmDprEntry.on_date, PmDprManpower.contractor))
        for project_id, day, contractor, count in db.execute(manpower_query):
            value = int(count or 0)
            daily = manpower_daily.setdefault(project_id, {})
            daily[day.day] = daily.get(day.day, 0) + value
            contractor_daily.setdefault(project_id, {}).setdefault(contractor, {})[day.day] = value
    for p, m in pairs:
        st = stats.get(ap.get(p.id, ""))
        is_released = m.admin_released or not gate_missing(p, approval_values.get(p.id, {}), m, threshold)
        dpr_active = bool(st) and m.stage == R.ONGOING and not m.dropped and is_released
        finish = m.expected_finish or p.planned_completion_date
        rows.append({"id": p.id, "code": m.business_no, "name": p.name, "stage": R.STAGES[m.stage], "dprActive": dpr_active,
                     "capexActual": capex_actual.get(p.id),
                     "scheduledFinish": p.planned_completion_date, "expectedFinish": finish, "delayReason": m.delay_reason or "",
                     "scheduledDaysRemaining": (p.planned_completion_date - a.today).days if p.planned_completion_date else None,
                     "daysToFinish": (finish - a.today).days if finish else None,
                     "manpowerDaily": manpower_daily.get(p.id, {}), "contractorManpowerDaily": contractor_daily.get(p.id, {}),
                     "manpowerToday": manpower_daily.get(p.id, {}).get(a.today.day) if reporting_month is not None and R.fy_month_start(fy, reporting_month).month == a.today.month and R.fy_month_start(fy, reporting_month).year == a.today.year else None,
                     "source": "S-Curve plan" if st else "Manual", "plan": st["plan"].name if st else None,
                     "planned": st["planned"] if st else None, "actual": st["actual"] if st else f(m.progress),
                     "monthly": st["monthly"] if st else None, "activities": []})
        if st:
            activity_curves = []
            for x in st["activities"]:
                planned = actual = x["actual_till_last_fy"]
                curve = []
                for i in range(12):
                    planned += x["months"][i]
                    actual += x["actual_months"][i]
                    scope = x["scope_qty"]
                    curve.append({"label": st["monthly"][i]["label"],
                                  "plan": round(min(planned / scope, 1) * 100, 2) if scope else 0,
                                  "actual": (round(min(actual / scope, 1) * 100, 2) if scope else 0) if st["monthly"][i]["actual"] is not None else None})
                daily_curve = []
                if reporting_month is not None:
                    import calendar
                    first = R.fy_month_start(fy, reporting_month)
                    days = calendar.monthrange(first.year, first.month)[1]
                    line = x.get("lineage") or x["id"]
                    cumulative = 0.0
                    scope = x["scope_qty"]
                    for day_number in range(1, days + 1):
                        cumulative += daily_actuals.get((p.id, line, day_number), 0)
                        actual_date = date(first.year, first.month, day_number)
                        daily_curve.append({"label": str(day_number),
                            "plan": round(x["months"][reporting_month] * day_number / days / scope * 100, 2) if scope else None,
                            "actual": round(cumulative / scope * 100, 2) if scope and actual_date <= a.today else None})
                activity_curves.append({"id": x["id"], "daily": daily_curve, "group": x["grp"], "name": x["name"], "monthly": curve,
                                        "scope": x["scope_qty"], "uom": x["uom"], "opening": x["actual_till_last_fy"],
                                        "monthPlan": x["months"][reporting_month] if reporting_month is not None else None,
                                        "monthActual": x["actual_months"][reporting_month] if reporting_month is not None else None,
                                        "fyPlan": x["planned_fy"], "fyActual": x["actual_fy"],
                                        "cumulativePlan": x["cum_plan_to_date"], "cumulativeActual": x["cum_actual"]})
            rows[-1]["activities"] = activity_curves
            g: dict[str, dict] = {}
            for x in st["activities"]:
                k = x["grp"] or "General"
                y = g.setdefault(k, {"weight": 0.0, "plan": 0.0, "actual": 0.0})
                y["weight"] += x["weight"]
                y["plan"] += x["weight"] * x["pct_planned"] / 100
                y["actual"] += x["weight"] * x["pct_actual"] / 100
            for k, y in g.items():
                groups.append({"projectId": p.id, "project": m.business_no, "projectName": p.name, "group": k, "weight": round(y["weight"], 2),
                               "planned": round(y["plan"] / y["weight"] * 100, 2) if y["weight"] else 0,
                               "actual": round(y["actual"] / y["weight"] * 100, 2) if y["weight"] else 0})
    months = [R.fy_month_label(fy, i) for i in range(12)]
    with_plan = [r for r in rows if r["monthly"]]
    portfolio = []
    for i in range(12):
        pl = [r["monthly"][i]["plan"] for r in with_plan]
        ac = [r["monthly"][i]["actual"] for r in with_plan if r["monthly"][i]["actual"] is not None]
        portfolio.append({"label": months[i], "plan": round(sum(pl) / len(pl), 2) if pl else None,
                          "actual": round(sum(ac) / len(ac), 2) if ac and len(ac) == len(with_plan) else None})
    return ok({"fy": fy, "projects": rows, "groups": groups, "portfolio": portfolio, "months": months,
               "reportMonth": months[reporting_month] if reporting_month is not None else None,
               "tvActivitySeconds": int(settings_of(db, a.user.organization_id).tv_activity_seconds or 5),
               "serverTime": datetime.now(timezone.utc).isoformat()})
