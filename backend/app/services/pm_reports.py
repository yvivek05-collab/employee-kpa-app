"""Project Monitoring / Project PPM reports (2026-11-21).

Formats follow SutradharPM (project-brain-web/frontend main.jsx ReportsView and backend/app/reports/report_routes.py):
MoS CAPEX Format, Physical & Financial Progress Report, CAPEX PMC Report, Weekly Report, Physical Progress PMC,
DPR Project Till Summary and Daily Report, CAPEX Report, Corporate / Plant Level AMR registers and the Physical
Progress Summary; plus a PPM Project Health report. All money in ₹ crore.

Data flow (input → table → report):
* Project MM Approval & Contract Data → pm_approval_values (Stage-II date/cost), projects (LOA, contract effective
  date = start, schedule finish, base cost + ITC) → gross cost, category (≥ AMR threshold = Corporate AMR), dates.
* Monitoring → S-Curve Planning → pm_scurve_plans / pm_plan_activities (scope, weight, actual till last FY,
  monthly plan); DPR → pm_dpr_entries / pm_dpr_actuals / pm_dpr_manpower → weighted physical % (plan vs actual).
* CAPEX plans (BE / RE, effective) → pm_capex_rows (monthly plan) and pm_capex.be / re.
* Project Finance → pm_capex_actuals (monthly actual), pm_capex.opening (expenditure up to last FY),
  fin_capital_spares (Spares & Capital Repairs).
* Plant Level AMR Scheme → pm_plant_amr_monthly (expected finish per month, physical %, EDC / IDC).
* Corporate / Plant AMR masters → pm_corporate_amr / pm_plant_amr (agency, sanction, anticipated cost, AT / scheme no.).

Corrections against the reference app (documented there as bugs): "BE/RE" uses RE once an RE plan is effective;
"total till month" physical % is cumulative (last FY + FY to date); the PMC cumulative % includes the report month;
projects of exactly ₹50 Cr fall in the "> ₹50 Cr" band; Stage-II projects are reported as Stage-II.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from fastapi import HTTPException
from sqlalchemy import select, func
from app.models import (
    FinCapitalSpare, PmCapex, PmCapexActual, PmCapexPlan, PmCapexRow, PmContract, PmCorporateAmr, PmDprActual, PmDprEntry,
    PmDprManpower, PmPlantAmr, PmPlantAmrMonthly, PpmRecord,
)
from app.services import monitoring_rules as R
from app.services.delay_reason import plain_delay_reason
from app.services.monitoring_progress import active_plan_ids, plan_stats

f = lambda v: float(v or 0)  # noqa: E731
STATUSES = [("On Time", "On Time"), ("Delay < 1 Yr.", "Delay < 1 Yr."), ("Delay > 1 Yr.", "Delay > 1 Yr.")]
MONTHS = R.MONTHS


def dmy(d: date | None) -> str:
    return d.strftime("%d/%m/%y") if d else "-"


def pct_of(q: float, scope: float) -> float:
    return min(q / scope, 1.0) * 100 if scope else 0.0


# ------------------------------------------------------------------ catalogue
CATALOG = [
    {"key": "mos-capex", "group": "MoS CAPEX", "title": "MoS CAPEX Format", "params": ["fy", "month"],
     "description": "Overview of CAPEX projects: implementation from last FY / started this FY, Corporate vs Plant Level AMR, "
                    "on time / delayed, milestone payments, new projects, spares."},
    {"key": "physical-financial", "group": "MoS CAPEX", "title": "Physical & Financial Progress Report", "params": ["fy", "month"],
     "description": "Overview table plus project-wise CAPEX progress (cost, dates, physical %, CAPEX till last FY / target / spent)."},
    {"key": "capex-pmc", "group": "MoS CAPEX", "title": "CAPEX PMC Report", "params": ["fy", "month"],
     "description": "Format for Projects-PMC: new vs ongoing projects and timeline analysis (< ₹50 Cr / ≥ ₹50 Cr)."},
    {"key": "weekly", "group": "MoS CAPEX", "title": "Weekly Report", "params": ["fy", "month", "project"], "projects": "corporate",
     "description": "Synopsis of package and progress of package for one Corporate AMR project."},
    {"key": "physical-pmc", "group": "Physical Progress", "title": "Physical Progress PMC", "params": ["fy", "month", "project"], "projects": "planned",
     "description": "Details of the project, activity-wise physical progress and manpower deployment for the month."},
    {"key": "progress-summary", "group": "Physical Progress", "title": "Physical Progress Summary", "params": ["fy", "month"],
     "description": "Planned vs actual physical progress of every ongoing project and activity group as on month end."},
    {"key": "dpr-summary", "group": "DPR", "title": "DPR Project Till Summary", "params": ["fy", "month", "project"], "projects": "planned",
     "description": "Project progress summary (quantity & %), CAPEX summary and manpower deployment status."},
    {"key": "dpr-daily", "group": "DPR", "title": "DPR Daily Report (monthly grid)", "params": ["fy", "month", "project"], "projects": "planned",
     "description": "Day-wise quantities of every activity and manpower by category for the month."},
    {"key": "capex-report", "group": "CAPEX", "title": "CAPEX Report", "params": ["fy", "month", "view"],
     "description": "Project-wise gross cost, expenditure till last FY, BE / RE and monthly / quarterly plan vs actual."},
    {"key": "corporate-amr", "group": "AMR Masters", "title": "Corporate AMR Master", "params": ["fy", "month"],
     "description": "Corporate AMR projects: approval, cost, CAPEX tracking, contract milestones, schedule and status."},
    {"key": "plant-amr", "group": "AMR Masters", "title": "Plant Level AMR Register", "params": ["fy", "month"],
     "description": "Plant Level AMR schemes: AT / scheme no., schedule, expected finish, status as on month end, CAPEX, EDC / IDC."},
]
# 2026-11-21: the PPM Project Health report (r_ppm_health, built on the PPM registers) is off the catalogue while
# the user redefines Project PPM; the function is kept for when registers return.
CATALOG_KEYS = {c["key"]: c for c in CATALOG}


# ------------------------------------------------------------------ collected data
@dataclass
class Proj:
    id: str
    name: str
    no: str
    reg: str
    stage: int
    stage_name: str
    cat: str
    leaf: bool
    gross: float
    base_net: float | None
    opening: float
    be: float
    re: float
    capex_fy: float
    plan_m: list[float]
    act_m: list[float]
    start: date | None
    finish: date | None
    expected: date | None
    revised: date | None
    completed_on: date | None
    loa: date | None
    stage2: date | None
    status: str
    delay_days: int
    pm_name: str
    dept: str
    agency: str
    anticipated: float | None
    sanction: str
    scheme_no: str
    remarks: str
    delay_reason: str
    schedule: str
    progress_manual: float
    plant_month: dict = field(default_factory=dict)
    edc: float = 0.0
    idc: float = 0.0
    plan: dict | None = None  # plan_stats entry

    @property
    def plant(self) -> bool:
        return self.cat == "Plant Level AMR"

    def exp_fy(self, m: int) -> float:
        return round(sum(self.act_m[: m + 1]), 4)

    def plan_fy(self, m: int) -> float:
        return round(sum(self.plan_m[: m + 1]), 4)


class Ctx:
    def __init__(self, db, a, fy: str, m: int):
        from app.api.v1.monitoring import settings_of
        self.db, self.a, self.fy, self.m = db, a, fy, m
        self.month_end = R.fy_month_end(fy, m)
        self.month_start = R.fy_month_start(fy, m)
        self.report_date: date | None = None
        self.as_on = min(self.month_end, a.today)
        self.label = R.fy_month_label(fy, m)
        self.org = a.user.organization_id
        self.threshold = float(settings_of(db, self.org).amr_threshold)
        self.prev = R.prev_fy(fy)
        self._projects: list[Proj] | None = None

    @property
    def fy_long(self) -> str:
        return f"{self.fy[:4]}-{int(self.fy[:4]) + 1}"

    @property
    def plant_label(self) -> str:
        return f"Plant Level AMR (<{self.threshold:g} Cr.)"

    @property
    def projects(self) -> list[Proj]:
        if self._projects is None:
            self._projects = collect(self)
        return self._projects

    def project(self, pid: str | None) -> Proj:
        p = next((x for x in self.projects if x.id == pid), None)
        if not p:
            raise HTTPException(422, "Choose a project for this report")
        return p


def status_on(stage: int, finish, expected, completed_on, start, as_on: date) -> tuple[str, int]:
    if stage >= R.COMPLETED and completed_on and completed_on <= as_on:
        return "Completed", 0
    if stage < R.ONGOING:
        return R.STAGES[stage], 0
    if start and start > as_on:
        return "Yet To Start", 0
    if not finish:
        return "On Time", 0
    days = ((expected or finish) - finish).days
    return ("Delay > 1 Yr." if days > 365 else "Delay < 1 Yr." if days > 0 else "On Time"), max(days, 0)


def collect(ctx: Ctx) -> list[Proj]:
    from app.api.v1.monitoring import approval_map, build_ctx, gross_cost_cr, pairs_for, serialize, CRORE
    db, a, fy, m = ctx.db, ctx.a, ctx.fy, ctx.m
    pairs = [(p, pm) for p, pm in pairs_for(db, a) if not pm.dropped and pm.stage < R.ARCHIVED]
    ids = [p.id for p, _ in pairs]
    if not ids:
        return []
    bctx = build_ctx(db, a, pairs)
    vals = approval_map(db, ids)
    # CAPEX: effective plan monthly values (RE plan wins once effective), actuals, opening
    plans = {pl.plan_type: pl for pl in db.scalars(select(PmCapexPlan).where(
        PmCapexPlan.organization_id == ctx.org, PmCapexPlan.fy == fy, PmCapexPlan.effective.is_(True)))}
    eff = plans.get("RE") or plans.get("BE")
    plan_rows: dict[str, list[float]] = {}
    if eff:
        for r in db.scalars(select(PmCapexRow).where(PmCapexRow.plan_id == eff.id, PmCapexRow.project_id.is_not(None))):
            mm = ([f(x) for x in (r.months or [])] + [0.0] * 12)[:12]
            plan_rows[r.project_id] = [x + y for x, y in zip(plan_rows.get(r.project_id, [0.0] * 12), mm)]
    ctx.effective_plan = eff
    acts: dict[str, list[float]] = {}
    for r in db.scalars(select(PmCapexActual).where(PmCapexActual.fy == fy, PmCapexActual.project_id.in_(ids))):
        acts.setdefault(r.project_id, [0.0] * 12)[r.m] = f(r.amount)
    capex = {c.project_id: c for c in db.scalars(select(PmCapex).where(PmCapex.fy == fy, PmCapex.project_id.in_(ids)))}
    earlier: dict[str, float] = {}
    for c in db.scalars(select(PmCapex).where(PmCapex.project_id.in_(ids), PmCapex.fy < fy)):
        earlier[c.project_id] = earlier.get(c.project_id, 0.0) + f(c.actual)
    corp = {c.project_id: c for c in db.scalars(select(PmCorporateAmr).where(PmCorporateAmr.project_id.in_(ids)))}
    plant = {c.project_id: c for c in db.scalars(select(PmPlantAmr).where(PmPlantAmr.project_id.in_(ids)))}
    contracts: dict[str, PmContract] = {}
    for c in db.scalars(select(PmContract).where(PmContract.project_id.in_(ids)).order_by(PmContract.award_date)):
        contracts.setdefault(c.project_id, c)
    sel_month = ctx.month_end.strftime("%Y-%m")
    fy_months = set(R.months_of(fy))
    monthly: dict[str, list[PmPlantAmrMonthly]] = {}
    for r in db.scalars(select(PmPlantAmrMonthly).where(PmPlantAmrMonthly.project_id.in_(ids)).order_by(PmPlantAmrMonthly.month)):
        monthly.setdefault(r.project_id, []).append(r)
    ap = active_plan_ids(db, fy, ids)
    stats = plan_stats(db, list(ap.values()), ctx.as_on, actual_through=ctx.report_date)
    out = []
    for p, pm in pairs:
        s = serialize(a, p, pm, bctx)
        values = vals.get(p.id, {})
        gross = gross_cost_cr(p, values)[0]
        c = capex.get(p.id)
        be, re_ = (f(c.be), f(c.re)) if c else (0.0, 0.0)
        capex_fy = re_ if (plans.get("RE") and re_) else be
        plan_m = plan_rows.get(p.id)
        if plan_m is None:
            plan_m = R.monthly_split(capex_fy, fy, p.start_date, p.planned_completion_date) \
                if capex_fy and p.start_date and p.planned_completion_date else [0.0] * 12
        recs = monthly.get(p.id, [])
        upto = [r for r in recs if r.month <= sel_month]
        expected = pm.expected_finish or p.planned_completion_date
        if s["category"] == "Plant Level AMR":
            with_ef = [r for r in upto if r.expected_finish]
            if with_ef:
                expected = with_ef[-1].expected_finish
        completed_on = pm.completed_on or p.actual_completion_date
        st, dd = status_on(pm.stage, p.planned_completion_date, expected, completed_on, p.start_date, ctx.as_on)
        cm, pl, con = corp.get(p.id), plant.get(p.id), contracts.get(p.id)
        agency = (cm.executing_agency if cm and cm.executing_agency else "") or (pl.executing_agency if pl and pl.executing_agency else "") \
            or ((con.executing_agency or con.contractor) if con else "")
        s2 = values.get("stage2_approval")
        last_pp = next((r.physical_progress for r in reversed(upto) if r.physical_progress is not None), None)
        out.append(Proj(
            id=p.id, name=p.name, no=s["displayNo"], reg=pm.project_no, stage=pm.stage, stage_name=R.STAGES[pm.stage], cat=s["category"],
            leaf=not bctx["children"].get(p.id), gross=round(gross, 4),
            base_net=float(p.base_value / CRORE) if p.base_value is not None else None,
            opening=f(c.opening) if c is not None and c.opening is not None else round(earlier.get(p.id, 0.0), 4),
            be=be, re=re_, capex_fy=capex_fy, plan_m=plan_m, act_m=acts.get(p.id, [0.0] * 12),
            start=p.start_date, finish=p.planned_completion_date, expected=expected, revised=p.eot_finish_date,
            completed_on=completed_on, loa=p.loa_date, stage2=s2.on_date if s2 else None, status=st, delay_days=dd,
            pm_name=s["pmName"] if s["pmName"] != "—" else "", dept=s["dept"], agency=agency,
            anticipated=f(cm.anticipated_cost) if cm and cm.anticipated_cost is not None else None,
            sanction=(f"{cm.sanction_letter_no} {dmy(cm.sanction_date) if cm.sanction_date else ''}".strip() if cm else ""),
            scheme_no=pl.scheme_no if pl else "", remarks=(pl.remarks if pl else (cm.remarks if cm else "")) or "",
            delay_reason=plain_delay_reason(pm.delay_reason),
            schedule=f"{p.schedule_count} {p.schedule_unit}(s)" if p.schedule_count else "",
            progress_manual=f(last_pp) if last_pp is not None else f(pm.progress),
            plant_month={"physical": f(last_pp) if last_pp is not None else None},
            edc=sum(f(r.edc) for r in upto if r.month in fy_months), idc=sum(f(r.idc) for r in upto if r.month in fy_months),
            plan=stats.get(ap.get(p.id, "")),
        ))
    return out


# ------------------------------------------------------------------ physical progress helpers
def phys(p: Proj, m: int) -> dict | None:
    """Weighted physical % as on the end of FY month m from the active S-Curve plan."""
    if not p.plan:
        return None
    rows, W = [], 0.0
    tot = {"last": 0.0, "fy_plan": 0.0, "fy_act": 0.0, "cum_plan": 0.0, "cum_act": 0.0, "ftm_plan": 0.0, "ftm_act": 0.0}
    for x in p.plan["activities"]:
        sc, w, atl = x["scope_qty"], x["weight"], x["actual_till_last_fy"]
        pm_, am = x["months"], x["actual_months"]
        r = {"grp": x["grp"] or "General", "name": x["name"], "uom": x["uom"], "scope": sc, "weight": w, "atl": atl,
             "ftm_plan": pm_[m], "ftm_act": am[m], "fy_plan": sum(pm_[: m + 1]), "fy_act": sum(am[: m + 1]),
             "next_plan": pm_[m + 1] if m < 11 else 0.0, "days": {}}
        r["cum_plan"], r["cum_act"] = atl + r["fy_plan"], atl + r["fy_act"]
        for k in ("last", "fy_plan", "fy_act", "cum_plan", "cum_act", "ftm_plan", "ftm_act"):
            q = atl if k == "last" else r[k]
            r["p_" + k] = pct_of(q, sc)
            tot[k] += w * r["p_" + k]
        r["p_next"] = pct_of(r["next_plan"], sc)
        W += w
        rows.append(r)
    div = W or 100.0
    return {"rows": rows, **{k: round(v / div, 2) for k, v in tot.items()}, "plan_name": p.plan["plan"].name,
            "next": round(sum(r["weight"] * r["p_next"] for r in rows) / div, 2)}


# ------------------------------------------------------------------ model helpers
def H(*cells) -> list[dict]:
    return [c if isinstance(c, dict) else {"t": c} for c in cells]


def C(t: str, cs: int = 1, rs: int = 1) -> dict:
    return {"t": t, "cs": cs, "rs": rs}


def row(cells: list, k: str = "item") -> dict:
    return {"c": cells, "k": k}


def model(ctx: Ctx, title: str, tables: list[dict], subtitle: list[str] | None = None, footer: str = "All amounts in Rs crore") -> dict:
    org_name = getattr(ctx, "org_name", "")
    sub = [f"FY {ctx.fy} · Report month {ctx.label} · Data as on {ctx.as_on:%d-%m-%Y}" + (f" · {org_name}" if org_name else "")]
    return {"title": title, "subtitle": (subtitle or []) + sub, "tables": tables, "footer": footer}


def agg(ps: list[Proj], m: int) -> dict:
    return {"n": len(ps), "cost": round(sum(p.gross for p in ps), 2), "last": round(sum(p.opening for p in ps), 2),
            "capex": round(sum(p.capex_fy for p in ps), 2), "exp": round(sum(p.exp_fy(m) for p in ps), 2),
            "total": round(sum(p.opening + p.exp_fy(m) for p in ps), 2)}


def progress_text(ps: list[Proj]) -> str:
    out = []
    for i, (st, lab) in enumerate([("On Time", "On time"), ("Delay < 1 Yr.", "Delay<1"), ("Delay > 1 Yr.", "Delay>1")]):
        g = [p for p in ps if p.status == st]
        out.append(f"{['i', 'ii', 'iii'][i]}. {lab}-{len(g)}--Rs.{sum(p.gross for p in g):,.2f}")
    return "\n".join(out)


def ongoing_status(p: Proj) -> str:
    """Bucket of an ongoing project for the MoS rows (Yet To Start counts as On Time)."""
    return p.status if p.status in ("Delay < 1 Yr.", "Delay > 1 Yr.") else "On Time"


# ------------------------------------------------------------------ MoS overview rows (shared by MoS, P&F, PMC)
def overview(ctx: Ctx) -> dict:
    m, fy = ctx.m, ctx.fy
    leaf = [p for p in ctx.projects if p.leaf]
    fs = R.fy_start(fy)
    ongoing = [p for p in leaf if (p.stage == R.ONGOING) or (p.stage >= R.COMPLETED and (not p.completed_on or p.completed_on > ctx.month_end))]
    for p in ongoing:
        p.bucket = "last" if p.start and p.start < fs else "current"
        p.mos_status = ongoing_status(p)
    completed = [p for p in leaf if p.stage >= R.COMPLETED and p.completed_on and p.completed_on <= ctx.month_end
                 and (p.completed_on >= fs or p.exp_fy(m) or p.capex_fy)]
    pre = [p for p in leaf if p.stage < R.ONGOING]
    rows: list[dict] = []

    def add(sn, label, ps, kind, progress=None, blank=(), show_items=False, extra=None):
        a_ = extra or agg(ps, m)
        vals = [sn, label, a_["n"], a_["cost"], a_["last"], a_["capex"], a_["exp"], a_["total"], progress if progress is not None else ""]
        for i in blank:
            vals[i] = ""
        rows.append({"cells": vals, "k": kind, "ps": ps, "agg": a_})
        if show_items:
            for p in sorted(ps, key=lambda x: -x.gross):
                rows.append({"cells": ["", f"{p.name} ({p.no})", 1, p.gross, p.opening, p.capex_fy, p.exp_fy(m), round(p.opening + p.exp_fy(m), 2),
                                       p.status + (f" ({p.delay_days} d)" if p.delay_days else "")], "k": "item", "ps": [p], "project": p})

    cats = [("Corporate AMR", "Corporate AMR"), ("Plant Level AMR", ctx.plant_label)]
    for sec, label, bucket in (("1", "Being Implemented from Last FY", "last"), ("2", f"Implementation Started During FY {fy}", "current")):
        sp = [p for p in ongoing if p.bucket == bucket]
        add(sec, label, sp, "section", progress_text([_s(p) for p in sp]))
        for i, (cat, clabel) in enumerate(cats, 1):
            cp = [p for p in sp if p.cat == cat]
            add(f"{sec}.{i}", clabel, cp, "group", progress_text([_s(p) for p in cp]))
            for j, (st, slabel) in enumerate(STATUSES, 1):
                add(f"{sec}.{i}.{j}", slabel, [p for p in cp if p.mos_status == st], "sub", show_items=True)
    add("3", "Total Ongoing projects", ongoing, "section", progress_text([_s(p) for p in ongoing]))
    for j, (st, slabel) in enumerate(STATUSES, 1):
        add(f"3.{j}", slabel, [p for p in ongoing if p.mos_status == st], "sub")
    rows.append({"marker": "end_ongoing"})
    # Milestone payments in completed projects (only the CAPEX / expenditure columns)
    mep = [p for p in completed if "mep" in p.name.lower()]
    corp_c = [p for p in completed if p not in mep and not p.plant]
    plant_c = [p for p in completed if p not in mep and p.plant]
    plant_all = [p for p in ctx.projects if p.plant]
    edc = round(sum(p.edc + p.idc for p in plant_all), 2)
    ms_agg = agg(completed, m)
    ms_agg = {**ms_agg, "exp": round(ms_agg["exp"] + edc, 2), "total": round(ms_agg["total"] + edc, 2)}
    add("", "Milestone payments in completed projects incl. MEP", completed, "section", blank=(2, 3, 4), extra=ms_agg)
    add("", "MEP", mep, "item", blank=(2, 3, 4))
    add("", "Corporate AMR Schemes", corp_c, "item", blank=(2, 3, 4))
    pc_agg = agg(plant_c, m)
    pc_agg = {**pc_agg, "exp": round(pc_agg["exp"] + edc, 2), "total": round(pc_agg["total"] + edc, 2)}
    add("", f"Plant AMR(<{ctx.threshold:g} Cr.)-Completed/ EDC", plant_c, "group", blank=(2, 3, 4), extra=pc_agg)
    add("", "EDC & IDC", [], "item", blank=(2, 3, 4, 5), extra={"n": "", "cost": "", "last": "", "capex": "", "exp": edc, "total": edc})
    add("", f"Plant AMR(<{ctx.threshold:g} Cr.)-old schemes", [p for p in plant_c if p.start and p.start < fs], "item", blank=(2, 3, 4))
    add("", f"Plant AMR(<{ctx.threshold:g} Cr.)-new schemes", [p for p in plant_c if not (p.start and p.start < fs)], "item", blank=(2, 3, 4))
    # New projects
    t3a = [p for p in pre if p.stage in (R.TENDERING, R.STAGE2)]
    t3b = [p for p in pre if p.stage < R.TENDERING]
    add("3a", "New Projects under tendering/ final approval and contract award", t3a, "section")
    add("", "Corporate AMR - under tendering", [p for p in t3a if not p.plant and p.stage == R.TENDERING], "item", show_items=True)
    add("", "Corporate AMR - under final approval and contract award (Stage-II)", [p for p in t3a if not p.plant and p.stage == R.STAGE2], "item", show_items=True)
    add("", f"Plant AMR(<{ctx.threshold:g} Cr.)", [p for p in t3a if p.plant], "item", show_items=True)
    add("3b", "New Projects under Stage-1 approval", t3b, "section")
    add("", "Corporate AMR - up to Stage-1 approval", [p for p in t3b if not p.plant], "item", show_items=True)
    add("", f"Plant AMR(<{ctx.threshold:g} Cr.) - up to Stage-1 approval", [p for p in t3b if p.plant], "item", show_items=True)
    add("", "Total New projects under consideration (3a+3b)", pre, "group")
    # Spares & Capital Repairs (Project Finance lines; CAPEX plan rows labelled spares / capital repairs give the target)
    sp_act = [0.0] * 12
    for s_ in ctx.db.scalars(select(FinCapitalSpare).where(FinCapitalSpare.organization_id == ctx.org, FinCapitalSpare.fy == fy)):
        for i, v in enumerate(([f(x) for x in (s_.months or [])] + [0.0] * 12)[:12]):
            sp_act[i] += v
    sp_target = 0.0
    eff = getattr(ctx, "effective_plan", None)
    if eff:
        for r in ctx.db.scalars(select(PmCapexRow).where(PmCapexRow.plan_id == eff.id, PmCapexRow.project_id.is_(None))):
            lab = (r.label or "").lower()
            if "spare" in lab or "capital repair" in lab:
                sp_target += sum(f(x) for x in (r.months or []))
    sp_exp = round(sum(sp_act[: m + 1]), 2)
    spares = {"n": "", "cost": round(sp_target, 2) or "", "last": "", "capex": round(sp_target, 2), "exp": sp_exp, "total": sp_exp}
    add("", "Spares & Capital Repairs", [], "group", extra=spares)
    add("", "Other schemes/ JVs", [], "item", extra={"n": "", "cost": "", "last": "", "capex": "", "exp": "", "total": ""})
    on, nw = agg(ongoing, m), agg(pre, m)
    total = {"n": on["n"] + nw["n"], "cost": round(on["cost"] + nw["cost"], 2), "last": round(on["last"] + nw["last"], 2),
             "capex": round(on["capex"] + nw["capex"] + ms_agg["capex"] + spares["capex"], 2),
             "exp": round(on["exp"] + nw["exp"] + ms_agg["exp"] + sp_exp, 2),
             "total": round(on["total"] + nw["total"] + ms_agg["total"] + sp_exp, 2)}
    add("", "Total", [], "total", extra=total)
    return {"rows": rows, "ongoing": ongoing, "pre": pre, "completed": completed, "spares": spares, "milestone": ms_agg, "new": nw, "on": on}


def _s(p: Proj) -> Proj:
    """Proj viewed with its MoS status bucket (progress_text reads .status)."""
    class V:
        pass
    v = V()
    v.status, v.gross = p.mos_status, p.gross
    return v


def mos_head(ctx: Ctx, capex_label: str = "(BE/RE) ", prog: bool = True) -> list[list[dict]]:
    y0 = int(ctx.fy[:4])
    cells = [C("S.N."), C("Category"), C("Total no. of Projects"), C("Total cost of Projects (Rs cr.)"),
             C(f"Expenditure incurred up to FY {y0 - 1}-{y0 % 100:02d} (Rs cr.)"), C(f"CAPEX for FY {ctx.fy} {capex_label}(Rs cr.)"),
             C(f"Expenditure in FY{ctx.fy} till {ctx.label} (Rs cr.)"), C("Total Expenditure (Rs cr.)")]
    if prog:
        cells.append(C("Progress of Projects in column 3 No. of projects: i. On time ii. Delayed up to 01 year iii. Delayed more than 01 year"))
    return [cells, [C(str(i)) for i in range(1, len(cells) + 1)]]


MOS_COLS = [{"fmt": "text", "w": 7}, {"fmt": "text", "w": 46}, {"fmt": "int", "w": 9}, {"fmt": "cr", "w": 12}, {"fmt": "cr", "w": 13},
            {"fmt": "cr", "w": 12}, {"fmt": "cr", "w": 13}, {"fmt": "cr", "w": 12}, {"fmt": "text", "w": 30}]


def r_mos(ctx: Ctx) -> dict:
    ov = overview(ctx)
    rows = [row(r["cells"], r["k"]) for r in ov["rows"] if "cells" in r]
    t = {"title": "Overview of CAPEX Projects", "head": mos_head(ctx), "cols": MOS_COLS, "rows": rows,
         "note": "Status as on month end: delay = expected (or revised) finish − scheduled finish; > 365 days = Delay > 1 Yr. "
                 "Point 1 = implementation (contract effective date) before 1 April; point 2 = during the FY."}
    return model(ctx, "Overview of RSP CAPEX Projects (MoS CAPEX Format)", [t],
                 footer="All amounts in Rs crore · Column order and values match the MoS CAPEX format")


def r_physical_financial(ctx: Ctx) -> dict:
    ov = overview(ctx)
    rows, prog = [], True
    for r in ov["rows"]:
        if r.get("marker") == "end_ongoing":
            prog = False
            continue
        cells = list(r["cells"])
        if not prog:
            cells[8] = ""
        rows.append(row(cells, r["k"]))
    t1 = {"title": "Overview of CAPEX Projects", "head": mos_head(ctx, ""), "cols": MOS_COLS, "rows": rows}
    m = ctx.m
    y0 = int(ctx.fy[:4])
    fyl = f"FY{y0 % 100:02d}-{(y0 + 1) % 100:02d}"
    head = [[C("SN"), C("Name of Project / Package"), C("i. Total Project Cost ii. Revised cost (Rs cr.), if any"),
             C("i. Date of approval ii. Date of award of contract (dd/mm/yy)"), C("i. Original date of completion ii. Revised date of completion (dd/mm/yy)"),
             C(f"Physical Progress (%) i. till Mar. {y0} ii. planned during {fyl} iii. total till {ctx.label}"),
             C(f"CAPEX till 31.3.{y0 % 100:02d} (Rs cr.)"), C(f"CAPEX target for {fyl} (Rs cr.)"), C(f"CAPEX expenditure made in {fyl} (Rs cr.)"),
             C(f"Cumm CAPEX expd till the Month {ctx.label} (Rs cr.)"), C("Reasons of delay, if any")],
            [C(str(i)) for i in range(1, 12)]]
    cols = [{"fmt": "text", "w": 5}, {"fmt": "text", "w": 40}, {"fmt": "text", "w": 15}, {"fmt": "text", "w": 15}, {"fmt": "text", "w": 15},
            {"fmt": "text", "w": 22}, {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 12}, {"fmt": "text", "w": 24}]
    big = sorted([p for p in ov["ongoing"] if p.gross >= 50 or p.gross == 0], key=lambda x: -x.gross)
    small = [p for p in ov["ongoing"] if 0 < p.gross < 50]
    body = [row(["A.", "Projects >= Rs 50 Cr.", "", "", "", "", "", "", "", "", ""], "section")]
    for i, p in enumerate(big, 1):
        ph = phys(p, m)
        if ph:
            ptxt = f"i. {ph['last']:.2f}%\nii. {ph['fy_plan']:.2f}%\niii. {ph['cum_act']:.2f}%"
        else:
            ptxt = f"iii. {p.progress_manual:.2f}% (manual)"
        rev = p.anticipated if p.anticipated and abs(p.anticipated - p.gross) > 0.005 else None
        body.append(row([str(i), f"{p.name} ({p.no})", f"i. {p.gross:,.2f}\nii. {f'{rev:,.2f}' if rev else '-'}",
                         f"i. {dmy(p.stage2)}\nii. {dmy(p.loa or p.start)}", f"i. {dmy(p.finish)}\nii. {dmy(p.revised or p.expected)}",
                         ptxt, p.opening, p.capex_fy, p.exp_fy(m), round(p.opening + p.exp_fy(m), 2), p.delay_reason or "-"]))
    a_ = agg(small, m)
    body.append(row(["", f"Projects < Rs. 50 Cr. {len(small)} Nos", f"{a_['cost']:,.2f}", "", "", "", a_["last"], a_["capex"], a_["exp"], a_["total"], ""], "group"))
    tot = agg(ov["ongoing"], m)
    body.append(row(["", "Total", f"{tot['cost']:,.2f}", "", "", "", tot["last"], tot["capex"], tot["exp"], tot["total"], ""], "total"))
    t2 = {"title": "Project-wise CAPEX Progress", "head": head, "cols": cols, "rows": body,
          "note": "Physical progress from the active S-Curve plan and DPR actuals (weighted by activity weightage): "
                  "i. actual till last FY, ii. planned during the FY up to the report month, iii. cumulative actual till the report month."}
    return model(ctx, f"Physical and Financial Progress Report of CAPEX Projects for FY{ctx.fy}", [t1, t2],
                 subtitle=[f"As On Date: {ctx.month_end:%d-%m-%Y} · Plant / Location: All"])


def r_capex_pmc(ctx: Ctx) -> dict:
    ov = overview(ctx)
    m = ctx.m
    y0 = int(ctx.fy[:4])
    head = [[C("PARTICULARS", rs=2), C("CATEGORY", rs=2), C("NO. OF PROJECTS", rs=2), C("TOTAL COST (RS CR)", rs=2),
             C(f"EXPENDITURE INCURRED UP TO FY {y0 - 1}-{y0 % 100:02d} (RS CR)", rs=2), C(f"FINANCIAL PROGRESS IN FY{ctx.fy} (RS CR)", cs=2),
             C(f"TOTAL EXPD TILL {ctx.label.upper()} (RS CR)", rs=2)],
            [C("CAPEX TARGET"), C(f"EXPD IN FY{ctx.fy}")]]
    cols = [{"fmt": "text", "w": 40}, {"fmt": "text", "w": 18}, {"fmt": "int", "w": 10}, {"fmt": "cr", "w": 13}, {"fmt": "cr", "w": 14},
            {"fmt": "cr", "w": 12}, {"fmt": "cr", "w": 12}, {"fmt": "cr", "w": 14}]

    def line(label, catg, a_, k="item"):
        return row([label, catg, a_["n"], a_["cost"], a_["last"], a_["capex"], a_["exp"], a_["total"]], k)

    nw, on = ov["new"], ov["on"]
    tp = {k: (round(nw[k] + on[k], 2) if k != "n" else nw[k] + on[k]) for k in nw}
    rows = [line("New projects (yet to be awarded)", "", nw), line("Ongoing Projects", "", on), line("TOTAL PROJECTS", "", tp, "group")]
    for band, test in ((f"TIMELINE OF ONGOING PROJECTS (< Rs50 CRORE)", lambda p: 0 < p.gross < 50),
                       (f"TIMELINE OF ONGOING PROJECTS (>= Rs50 CRORE)", lambda p: p.gross >= 50 or p.gross == 0)):
        bp = [p for p in ov["ongoing"] if test(p)]
        rows.append(line(band, "", agg(bp, m), "section"))
        for st, lab in (("On Time", "Ontime"), ("Delay < 1 Yr.", "Delay<1Yr."), ("Delay > 1 Yr.", "Delay>1Yr.")):
            rows.append(line("", lab, agg([p for p in bp if p.mos_status == st], m)))
    rows.append(row(["OTHER PAYMENTS RELATED TO PROJECTS / CAPEXs", "", "", "", "", "", "", ""], "section"))
    ms, sp = ov["milestone"], ov["spares"]
    rows.append(row(["Milestone payments in completed projects", "", "", "", "", ms["capex"], ms["exp"], ms["total"]]))
    rows.append(row(["Spares / Capital repair", "", "", "", "", sp["capex"], sp["exp"], sp["total"]]))
    rows.append(row(["Other schemes / JV proj", "", "", "", "", "", "", ""]))
    rows.append(row(["TOTAL", "", tp["n"], tp["cost"], tp["last"], round(tp["capex"] + ms["capex"] + (sp["capex"] or 0), 2),
                     round(tp["exp"] + ms["exp"] + sp["exp"], 2), round(tp["total"] + ms["total"] + sp["total"], 2)], "total"))
    t = {"title": "TIMELINE ANALYSIS OF ONGOING PROJECTS", "head": head, "cols": cols, "rows": rows}
    return model(ctx, "FORMAT FOR PROJECTS-PMC (CAPEX PMC Report)", [t])


def r_weekly(ctx: Ctx, pid: str | None) -> dict:
    p = ctx.project(pid)
    m = ctx.m
    ph = phys(p, m)
    lab = f"{MONTHS[m]}'{str(ctx.month_end.year)[-2:]}"
    y0 = int(ctx.fy[:4])
    rev_cost = p.anticipated if p.anticipated and abs(p.anticipated - p.gross) > 0.005 else None
    revised = p.revised if p.revised and p.revised != p.finish else (p.expected if p.expected and p.expected != p.finish else None)
    delay = (revised - p.finish).days if revised and p.finish else 0
    be_target = round(sum(p.plan_m), 2)
    act = p.exp_fy(m)
    fin_t = round((p.opening + p.plan_fy(m)) / p.gross * 100, 2) if p.gross else 0.0
    fin_a = round((p.opening + act) / p.gross * 100, 2) if p.gross else 0.0
    head1 = [[C("i.Original Cost ii.Revised cost (Rs Cr)", rs=2), C("Date of award of contract", rs=2),
              C("i.Original date of completion ii.Revised date of completion iii.No. of Time Extensions iv.Delay (days)", rs=2),
              C(f"Overall Physical Progress till the month {lab}", cs=2), C(f"CAPEX progress during FY {y0 % 100:02d}-{(y0 + 1) % 100:02d} (Rs Cr)", cs=2),
              C(f"Overall Financial Progress till the month {lab} (%)", cs=2)],
             [C("% Target"), C("% Actual"), C("BE target"), C("Actual"), C("Total Target till month"), C("Total Actual till month")]]
    t1 = {"title": "Synopsis of Package", "head": head1,
          "cols": [{"fmt": "text", "w": 16}, {"fmt": "text", "w": 12}, {"fmt": "text", "w": 24}, {"fmt": "pct", "w": 10}, {"fmt": "pct", "w": 10},
                   {"fmt": "cr", "w": 10}, {"fmt": "cr", "w": 10}, {"fmt": "pct", "w": 12}, {"fmt": "pct", "w": 12}],
          "rows": [row([f"i. {p.gross:,.2f}\nii. {f'{rev_cost:,.2f}' if rev_cost else '-'}", dmy(p.loa or p.start),
                        f"i. {dmy(p.finish)}\nii. {dmy(revised) if revised else 'NA'}\niii. {'-' if revised else 'NA'}\niv. {delay if revised else 'NA'}",
                        ph["cum_plan"] if ph else "", ph["cum_act"] if ph else p.progress_manual, be_target, act, fin_t, fin_a])]}
    head2 = [[C("Brief Description of Progress", rs=2), C("Total Scope (Nos/ CuM/MT)", rs=2), C(f"% Physical Progress during {lab}", cs=2),
              C(f"Total % progress till month {lab}", cs=2), C("Reasons of Shortfall (if any)", rs=2), C("Action taken", rs=2)],
             [C("Plan"), C("Actual"), C("Plan"), C("Actual")]]
    body = []
    for r in (ph["rows"] if ph else []):
        body.append(row([f"{r['grp']} - {r['name']}" if r["grp"] != "General" else r["name"], f"{r['scope']:,.2f} {r['uom']}".strip(),
                         r["p_ftm_plan"], r["p_ftm_act"], r["p_cum_plan"], r["p_cum_act"],
                         "Shortfall" if r["p_cum_act"] + 0.005 < r["p_cum_plan"] else "", ""]))
    if not body:
        body.append(row(["No active S-Curve plan for this FY", "", "", "", "", "", "", ""], "muted"))
    remarks = dpr_remarks(ctx, p.id)
    t2 = {"title": "Progress of Package", "head": head2,
          "cols": [{"fmt": "text", "w": 40}, {"fmt": "text", "w": 16}, {"fmt": "pct", "w": 10}, {"fmt": "pct", "w": 10}, {"fmt": "pct", "w": 10},
                   {"fmt": "pct", "w": 10}, {"fmt": "text", "w": 22}, {"fmt": "text", "w": 22}], "rows": body,
          "note": ("Hindrances recorded in DPR this month: " + " | ".join(remarks)) if remarks else None}
    return model(ctx, "Weekly Report", [t1, t2], subtitle=[f"Project Name: {p.name} ({p.no}) | Report Month: {ctx.label} | Category: {p.cat}"])


def dpr_remarks(ctx: Ctx, pid: str, limit: int = 6) -> list[str]:
    q = select(PmDprEntry.on_date, PmDprEntry.remarks).where(PmDprEntry.project_id == pid, PmDprEntry.on_date.between(ctx.month_start, ctx.report_date or ctx.month_end),
                                                             PmDprEntry.remarks != "").order_by(PmDprEntry.on_date.desc()).limit(limit)
    return [f"{d:%d-%m}: {t.strip()[:160]}" for d, t in ctx.db.execute(q) if t and t.strip()]


def manpower_month(ctx: Ctx, pid: str, start: date, end: date) -> tuple[dict[str, float], int, dict[date, dict[str, int]]]:
    """Average persons per filled day by category, number of filled days and day-wise counts."""
    daily: dict[date, dict[str, int]] = {}
    q = (select(PmDprEntry.on_date, PmDprManpower.category, func.sum(PmDprManpower.count))
         .join(PmDprEntry, PmDprEntry.id == PmDprManpower.entry_id)
         .where(PmDprEntry.project_id == pid, PmDprEntry.on_date.between(start, end))
         .group_by(PmDprEntry.on_date, PmDprManpower.category))
    for d, cat, n in ctx.db.execute(q):
        k = R.manpower_category(cat)
        daily.setdefault(d, {})
        daily[d][k] = daily[d].get(k, 0) + int(n or 0)
    days = len(daily)
    avg = {c: round(sum(v.get(c, 0) for v in daily.values()) / days, 1) if days else 0.0 for c in R.MANPOWER_CATEGORIES}
    return avg, days, daily


def r_physical_pmc(ctx: Ctx, pid: str | None) -> dict:
    p = ctx.project(pid)
    m = ctx.m
    ph = phys(p, m)
    t0 = {"title": "Contract", "head": [[C("Name of Agency"), C("LOA Date"), C("Effective Date of Contract")]],
          "cols": [{"fmt": "text", "w": 40}, {"fmt": "text", "w": 16}, {"fmt": "text", "w": 18}],
          "rows": [row([p.agency or "-", dmy(p.loa), dmy(p.start)])]}
    revised = p.revised
    overrun = 0
    if p.finish and (revised or p.expected):
        tgt = revised or p.expected
        overrun = max(0, (tgt.year - p.finish.year) * 12 + tgt.month - p.finish.month - (1 if tgt.day < p.finish.day else 0))
    original = p.base_net if p.base_net is not None else p.gross
    anticipated = p.anticipated if p.anticipated is not None else p.gross
    head = [[C("Date of Approval (dd/mm/yy)"), C("Date of awarding contract (dd/mm/yy)"), C("Original date of Completion (dd/mm/yy)"),
             C("Revised date of Completion (dd/mm/yy)"), C("Anticipated date of Completion (dd/mm/yy)"), C("Time Overrun (in months)"),
             C("Original Cost (Rs. Crore), Net of ITC"), C("Revised Cost (Rs. Crore)"), C("Anticipated Cost (Rs. Crore), Net of ITC"),
             C("Cost Overrun (Rs. Cr.)"), C("Cum. Exp. Till the month (Rs. Crore), Gross")], [C(str(i)) for i in range(1, 12)]]
    t1 = {"title": "Details of the Project", "head": head,
          "cols": [{"fmt": "text", "w": 11}] * 5 + [{"fmt": "int", "w": 10}, {"fmt": "cr", "w": 12}, {"fmt": "text", "w": 11}, {"fmt": "cr", "w": 12},
                                                    {"fmt": "cr", "w": 10}, {"fmt": "cr", "w": 12}],
          "rows": [row([dmy(p.stage2), dmy(p.loa), dmy(p.finish), dmy(revised), dmy(p.expected), overrun, original,
                        f"{p.anticipated:,.2f}" if p.anticipated is not None and abs(p.anticipated - p.gross) > 0.005 else "-",
                        anticipated, round(anticipated - original, 2), round(p.opening + p.exp_fy(m), 2)])]}
    body = []
    if ph:
        groups: dict[str, list[dict]] = {}
        for r in ph["rows"]:
            groups.setdefault(r["grp"], []).append(r)
        for g, rs in groups.items():
            W = sum(r["weight"] for r in rs) or 0
            wavg = (lambda k: round(sum(r["weight"] * r[k] for r in rs) / W, 2) if W else 0.0)
            ftm_p, ftm_a = wavg("p_ftm_plan"), wavg("p_ftm_act")
            body.append(row([g, wavg("p_cum_plan"), wavg("p_cum_act"), ftm_p, round(ftm_a / ftm_p * 100, 2) if ftm_p else ""], "group"))
            for r in rs:
                body.append(row([f"   {r['name']} ({r['uom']})", round(r["p_cum_plan"], 2), round(r["p_cum_act"], 2), round(r["p_ftm_plan"], 2),
                                 round(r["ftm_act"] / r["ftm_plan"] * 100, 2) if r["ftm_plan"] else ""]))
        body.append(row(["Overall (weighted)", ph["cum_plan"], ph["cum_act"], ph["ftm_plan"],
                         round(ph["ftm_act"] / ph["ftm_plan"] * 100, 2) if ph["ftm_plan"] else ""], "total"))
    else:
        body.append(row(["No active S-Curve plan for this FY", "", "", "", ""], "muted"))
    t2 = {"title": "Physical Progress", "head": [[C("Item Description of Progress (Main package)"), C("Overall % Target till the month"),
                                                   C("Cumulative % Complete on Current Month"), C("% Target for the month"), C("% Achievement for the month")]],
          "cols": [{"fmt": "text", "w": 46}, {"fmt": "pct", "w": 14}, {"fmt": "pct", "w": 14}, {"fmt": "pct", "w": 14}, {"fmt": "pct", "w": 14}],
          "rows": body, "note": "All values are in %. Achievement for the month = actual for the month ÷ target for the month."}
    avg, days, _ = manpower_month(ctx, p.id, ctx.month_start, ctx.month_end)
    mp = [row(["1", "Project Department (Rourkela Steel Plant)", "Executives", avg["RSP - Executive"]]),
          row(["", "", "Non-Executives", avg["RSP - Non Executive"]]),
          row(["2", f"{p.agency or 'Executing Agency'} Employees", "Executives", avg["Agency - Executive"]]),
          row(["", "", "Non-Executives", avg["Agency - Non Executive"]]),
          row(["3", f"Sub Contractors of {p.agency or 'Executing Agency'}", "Workers", avg["Contractor - Labour"]]),
          row(["", "", "Supervisor/Engineers", avg["Contractor - Supervisor"]]),
          row(["", "Total", "", round(sum(avg.values()), 1)], "total")]
    t3 = {"title": "Manpower Deployment - PMC Report", "head": [[C("SL. NO."), C("AGENCY"), C("MANPOWER"), C("TOTAL NUMBERS ENGAGED")]],
          "cols": [{"fmt": "text", "w": 8}, {"fmt": "text", "w": 40}, {"fmt": "text", "w": 20}, {"fmt": "num", "w": 14}], "rows": mp,
          "note": f"Average persons per day over {days} DPR day(s) with manpower in {ctx.label}."}
    return model(ctx, "Physical Progress of Different Project on Monthly Basis (Physical Progress PMC)", [t0, t1, t2, t3],
                 subtitle=[f"Project: {p.name} ({p.no}) · {p.cat}"])


def r_progress_summary(ctx: Ctx) -> dict:
    m = ctx.m
    ongoing = [p for p in ctx.projects if p.leaf and p.stage == R.ONGOING]
    rows, groups = [], []
    for i, p in enumerate(sorted(ongoing, key=lambda x: (x.cat, x.name)), 1):
        ph = phys(p, m)
        if ph:
            rows.append(row([str(i), f"{p.name} ({p.no})", p.cat, ph["plan_name"], ph["cum_plan"], ph["cum_act"], round(ph["cum_act"] - ph["cum_plan"], 2), p.status]))
            g: dict[str, list] = {}
            for r in ph["rows"]:
                g.setdefault(r["grp"], []).append(r)
            for k, rs in g.items():
                W = sum(r["weight"] for r in rs)
                pl = round(sum(r["weight"] * r["p_cum_plan"] for r in rs) / W, 2) if W else 0.0
                ac = round(sum(r["weight"] * r["p_cum_act"] for r in rs) / W, 2) if W else 0.0
                groups.append(row([p.no, p.name, k, round(W, 2), pl, ac, round(ac - pl, 2)]))
        else:
            rows.append(row([str(i), f"{p.name} ({p.no})", p.cat, "Manual / Plant scheme", "", p.progress_manual, "", p.status], "muted"))
    t1 = {"title": "Projects", "head": [[C("SN"), C("Project"), C("Category"), C("Source"), C(f"Planned % till {ctx.label}"),
                                          C(f"Actual % till {ctx.label}"), C("Variance %"), C("Status")]],
          "cols": [{"fmt": "text", "w": 5}, {"fmt": "text", "w": 44}, {"fmt": "text", "w": 16}, {"fmt": "text", "w": 24}, {"fmt": "pct", "w": 12},
                   {"fmt": "pct", "w": 12}, {"fmt": "pct", "w": 11}, {"fmt": "text", "w": 16}], "rows": rows}
    t2 = {"title": "Activity groups", "head": [[C("Project No."), C("Project"), C("Activity group"), C("Weight %"), C("Planned %"), C("Actual %"), C("Variance %")]],
          "cols": [{"fmt": "text", "w": 16}, {"fmt": "text", "w": 40}, {"fmt": "text", "w": 24}, {"fmt": "num", "w": 10}, {"fmt": "pct", "w": 11},
                   {"fmt": "pct", "w": 11}, {"fmt": "pct", "w": 11}], "rows": groups}
    return model(ctx, "Physical Progress Summary", [t1, t2], footer="Weighted physical progress from S-Curve plans and DPR actuals")


def r_dpr_summary(ctx: Ctx, pid: str | None) -> dict:
    p = ctx.project(pid)
    m = ctx.m
    ph = phys(p, m)
    nxt = MONTHS[(m + 1) % 12]
    head = [[C("Activity / Work Package", rs=2), C("Scope", rs=2), C("UOM", rs=2), C("Actual Till Last Financial Year", rs=2),
             C(f"For the Month - {ctx.label}", cs=2), C(f"FY-{ctx.fy}", cs=2), C("Cumulative Till Date", cs=2), C(f"Next Month Plan ({nxt})", rs=2)],
            [C("Plan"), C("Actual"), C("Plan"), C("Actual"), C("Plan"), C("Actual")]]
    cols = [{"fmt": "text", "w": 40}, {"fmt": "num", "w": 10}, {"fmt": "text", "w": 8}, {"fmt": "num", "w": 12}] + [{"fmt": "num", "w": 10}] * 6 + [{"fmt": "num", "w": 12}]
    body = []
    if ph:
        body.append(row(["Overall Progress", "100%", "%", f"{ph['last']:.2f}%", f"{ph['ftm_plan']:.2f}%", f"{ph['ftm_act']:.2f}%",
                         f"{ph['fy_plan']:.2f}%", f"{ph['fy_act']:.2f}%", f"{ph['cum_plan']:.2f}%", f"{ph['cum_act']:.2f}%", f"{ph['next']:.2f}%"], "total"))
        grp = None
        for r in ph["rows"]:
            if r["grp"] != grp:
                grp = r["grp"]
                body.append(row([grp, "", "", "", "", "", "", "", "", "", ""], "group"))
            body.append(row([f"{r['name']}", r["scope"], r["uom"], r["atl"], r["ftm_plan"], r["ftm_act"], r["fy_plan"], r["fy_act"],
                             r["cum_plan"], r["cum_act"], r["next_plan"]]))
            body.append(row(["   %", "100%", "%", f"{r['p_last']:.2f}%", f"{r['p_ftm_plan']:.2f}%", f"{r['p_ftm_act']:.2f}%", f"{r['p_fy_plan']:.2f}%",
                             f"{r['p_fy_act']:.2f}%", f"{r['p_cum_plan']:.2f}%", f"{r['p_cum_act']:.2f}%", f"{r['p_next']:.2f}%"], "muted"))
    else:
        body.append(row(["No active S-Curve plan for this FY"] + [""] * 10, "muted"))
    t1 = {"title": "Project Progress Summary ( Quantity & % )", "head": head, "cols": cols, "rows": body}
    g = p.gross or 0
    pc = (lambda v: f"{v / g * 100:.2f}%" if g else "")
    fyp, fya = p.plan_fy(m), p.exp_fy(m)
    nx = p.plan_m[m + 1] if m < 11 else 0.0
    t2 = {"title": "CAPEX SUMMARY ( Cr. & % )", "head": head, "cols": cols,
          "rows": [row(["Capex ( In Cr.)", g, "Cr.", p.opening, p.plan_m[m], p.act_m[m], fyp, fya, round(p.opening + fyp, 2), round(p.opening + fya, 2), nx]),
                   row(["   %", "100%", "%", pc(p.opening), pc(p.plan_m[m]), pc(p.act_m[m]), pc(fyp), pc(fya), pc(p.opening + fyp), pc(p.opening + fya), pc(nx)], "muted")],
          "note": "Scope = gross cost. Plan = effective CAPEX plan (BE / RE) month-wise; actual = Project Finance monthly actuals."}
    pm_start = R.fy_month_start(ctx.fy, m - 1) if m > 0 else R.fy_month_start(ctx.prev, 11)
    pm_end = ctx.month_start - timedelta(days=1)
    last_avg, _, _ = manpower_month(ctx, p.id, pm_start, pm_end)
    cur_avg, cur_days, _ = manpower_month(ctx, p.id, ctx.month_start, ctx.month_end)
    mrows = []
    for i, cat in enumerate(R.MANPOWER_CATEGORIES, 1):
        a_, b_ = last_avg[cat], cur_avg[cat]
        var = round(b_ - a_, 1)
        mrows.append(row([str(i), cat, a_, b_, var, f"{var / a_ * 100:+.1f}%" if a_ else ("New" if b_ else "-"),
                          "Increased" if var > 0 else "Decreased" if var < 0 else "Stable"]))
    ta, tb = round(sum(last_avg.values()), 1), round(sum(cur_avg.values()), 1)
    mrows.append(row(["", "Total Manpower", ta, tb, round(tb - ta, 1), f"{(tb - ta) / ta * 100:+.1f}%" if ta else "-",
                      "Increased" if tb > ta else "Decreased" if tb < ta else "Stable"], "total"))
    last_label = R.fy_month_label(ctx.fy, m - 1) if m > 0 else R.fy_month_label(ctx.prev, 11)
    t3 = {"title": "Manpower Deployment Status", "head": [[C("Sl. No."), C("Category"), C(f"{last_label} Average"), C(f"{ctx.label} Average"),
                                                           C("Variance (Current - Last)"), C("Current Month Indicator"), C("Status")]],
          "cols": [{"fmt": "text", "w": 7}, {"fmt": "text", "w": 28}, {"fmt": "num", "w": 13}, {"fmt": "num", "w": 13}, {"fmt": "num", "w": 13},
                   {"fmt": "text", "w": 13}, {"fmt": "text", "w": 12}], "rows": mrows,
          "note": f"Average = persons ÷ DPR days with manpower ({cur_days} day(s) in {ctx.label})."}
    tk = []
    if ph:
        att = [r["name"] for r in ph["rows"] if r["p_cum_act"] + 0.005 < r["p_cum_plan"]]
        tk.append(f"Overall cumulative: actual {ph['cum_act']:.2f}% vs plan {ph['cum_plan']:.2f}%.")
        if att:
            tk.append("Needs attention (actual below plan): " + ", ".join(att[:12]) + ("…" if len(att) > 12 else ""))
    rem = dpr_remarks(ctx, p.id)
    if rem:
        tk.append("Remarks / hindrances: " + " | ".join(rem))
    if tk:
        t3["note"] += "  Key takeaways: " + "  ".join(tk)
    return model(ctx, "DPR – Project Till Summary", [t1, t2, t3], subtitle=[f"Project: {p.name} ({p.no}) · Plan: {ph['plan_name'] if ph else '—'}"])


def r_dpr_daily(ctx: Ctx, pid: str | None) -> dict:
    p = ctx.project(pid)
    ndays = calendar.monthrange(ctx.month_start.year, ctx.month_start.month)[1]
    days = [ctx.month_start + timedelta(days=i) for i in range(ndays)]
    head = [[C("#"), C("Activity / Work Description"), C("UOM")] + [C(f"{d.day:02d}\n{d:%a}") for d in days] + [C("Total (Month)")]]
    cols = [{"fmt": "text", "w": 4}, {"fmt": "text", "w": 34}, {"fmt": "text", "w": 7}] + [{"fmt": "num", "w": 5}] * ndays + [{"fmt": "num", "w": 9}]
    body = []
    if p.plan:
        lin = {x["id"]: x for x in p.plan["activities"]}
        from app.models import PmPlanActivity
        acts = {a.id: a for a in ctx.db.scalars(select(PmPlanActivity).where(PmPlanActivity.plan_id == p.plan["plan"].id))}
        by_lineage = {(a.lineage or a.id): a.id for a in acts.values()}
        qty: dict[str, dict[date, float]] = {}
        lin_col = func.coalesce(PmPlanActivity.lineage, PmPlanActivity.id)
        q = (select(lin_col, PmDprEntry.on_date, PmDprActual.qty).join(PmDprEntry, PmDprEntry.id == PmDprActual.entry_id)
             .join(PmPlanActivity, PmPlanActivity.id == PmDprActual.activity_id)
             .where(PmDprEntry.project_id == p.id, PmDprEntry.on_date.between(ctx.month_start, ctx.month_end)))
        for ln, d, v in ctx.db.execute(q):
            aid = by_lineage.get(ln)
            if aid:
                qty.setdefault(aid, {})
                qty[aid][d] = qty[aid].get(d, 0.0) + f(v)
        grp, n = None, 0
        for x in p.plan["activities"]:
            if (x["grp"] or "General") != grp:
                grp = x["grp"] or "General"
                body.append(row(["", grp, ""] + [""] * ndays + [""], "group"))
            n += 1
            vals = [round(qty.get(x["id"], {}).get(d, 0.0), 2) or "" for d in days]
            body.append(row([str(n), x["name"], x["uom"]] + vals + [round(sum(qty.get(x["id"], {}).values()), 2)]))
        del lin
    else:
        body.append(row(["", "No active S-Curve plan for this FY", ""] + [""] * ndays + [""], "muted"))
    _, _, daily = manpower_month(ctx, p.id, ctx.month_start, ctx.month_end)
    body.append(row(["", "Manpower Category (No. of Persons)", ""] + [""] * ndays + [""], "section"))
    for cat in R.MANPOWER_CATEGORIES:
        vals = [daily.get(d, {}).get(cat, "") or "" for d in days]
        body.append(row(["", cat, "Nos"] + vals + [sum(daily.get(d, {}).get(cat, 0) for d in days)]))
    tots = [sum(daily.get(d, {}).values()) or "" for d in days]
    body.append(row(["", "TOTAL (Persons / Day)", ""] + tots + [sum(sum(v.values()) for v in daily.values())], "total"))
    t = {"title": f"Daily Report – {ctx.label}", "head": head, "cols": cols, "rows": body}
    return model(ctx, "DPR – Daily Report", [t], subtitle=[f"Project: {p.name} ({p.no})"], footer="Quantities in the activity's unit; manpower in persons")


def r_capex(ctx: Ctx, view: str) -> dict:
    m = ctx.m
    ps = [p for p in ctx.projects if p.leaf and (p.stage >= R.ONGOING or p.capex_fy or any(p.act_m))]
    ptype = "RE" if (getattr(ctx, "effective_plan", None) and ctx.effective_plan.plan_type == "RE") else "BE"
    base = [C("Project Head / Item", rs=2), C("Category", rs=2), C("Gross Cost", rs=2), C("Cum. Exp. (Last FY)", rs=2), C("BE (FY)", rs=2), C("RE (FY)", rs=2)]
    bcols = [{"fmt": "text", "w": 40}, {"fmt": "text", "w": 14}, {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 10}, {"fmt": "cr", "w": 10}]
    if view == "quarterly":
        periods = [(f"Q{q + 1}", list(range(q * 3, q * 3 + 3))) for q in range(4)]
    elif view == "fy":
        periods = []
    else:
        periods = [(R.fy_month_label(ctx.fy, i), [i]) for i in range(12)]
    head = [base + [C(lab, cs=2) for lab, _ in periods] + [C(f"Actual FY till {ctx.label}", rs=2), C("Total Exp. till date", rs=2), C(f"Utilisation % ({ptype})", rs=2)],
            [x for _ in periods for x in (C(ptype), C("Actual"))]]
    cols = bcols + [{"fmt": "cr", "w": 9}] * (2 * len(periods)) + [{"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 11}, {"fmt": "pct", "w": 10}]

    def line(label, cat, gross, last, be, re_, plan_m, act_m, k="item"):
        cells = [label, cat, gross, last, be, re_]
        for _, idx in periods:
            cells += [round(sum(plan_m[i] for i in idx), 2), round(sum(act_m[i] for i in idx), 2) if min(idx) <= m else ""]
        fa = round(sum(act_m[: m + 1]), 2)
        tgt = re_ if ptype == "RE" and isinstance(re_, (int, float)) and re_ else be
        cells += [fa, round((last or 0) + fa, 2) if last != "" else fa,
                  round(fa / tgt * 100, 2) if isinstance(tgt, (int, float)) and tgt else ""]
        return row(cells, k)

    body = []
    sections = [("Ongoing – Corporate AMR", lambda p: p.stage == R.ONGOING and not p.plant), ("Ongoing – " + ctx.plant_label, lambda p: p.stage == R.ONGOING and p.plant),
                ("Completed projects", lambda p: p.stage >= R.COMPLETED), ("New projects (pre-award)", lambda p: p.stage < R.ONGOING)]
    grand = {"gross": 0.0, "last": 0.0, "be": 0.0, "re": 0.0, "plan": [0.0] * 12, "act": [0.0] * 12}
    for title, test in sections:
        sp = sorted([p for p in ps if test(p)], key=lambda x: x.no)
        if not sp:
            continue
        sums = {"gross": sum(p.gross for p in sp), "last": sum(p.opening for p in sp), "be": sum(p.be for p in sp), "re": sum(p.re for p in sp),
                "plan": [sum(p.plan_m[i] for p in sp) for i in range(12)], "act": [sum(p.act_m[i] for p in sp) for i in range(12)]}
        body.append(line(title, "", round(sums["gross"], 2), round(sums["last"], 2), round(sums["be"], 2), round(sums["re"], 2), sums["plan"], sums["act"], "group"))
        for p in sp:
            body.append(line(f"   {p.no} · {p.name}", p.cat, p.gross, p.opening, p.be, p.re, p.plan_m, p.act_m))
        for k in ("gross", "last", "be", "re"):
            grand[k] += sums[k]
        grand["plan"] = [a_ + b_ for a_, b_ in zip(grand["plan"], sums["plan"])]
        grand["act"] = [a_ + b_ for a_, b_ in zip(grand["act"], sums["act"])]
    sp_act = [0.0] * 12
    names = []
    for s_ in ctx.db.scalars(select(FinCapitalSpare).where(FinCapitalSpare.organization_id == ctx.org, FinCapitalSpare.fy == ctx.fy)):
        names.append(s_.name)
        for i, v in enumerate(([f(x) for x in (s_.months or [])] + [0.0] * 12)[:12]):
            sp_act[i] += v
    if any(sp_act):
        body.append(line("Capital Repairs / Spares" + (f" ({', '.join(names)})" if names else ""), "", "", "", "", "", [0.0] * 12, sp_act, "group"))
        grand["act"] = [a_ + b_ for a_, b_ in zip(grand["act"], sp_act)]
    body.append(line("Total", "", round(grand["gross"], 2), round(grand["last"], 2), round(grand["be"], 2), round(grand["re"], 2), grand["plan"], grand["act"], "total"))
    eff = getattr(ctx, "effective_plan", None)
    t = {"title": f"CAPEX Report · {'Monthly' if view == 'monthly' else 'Quarterly' if view == 'quarterly' else 'FY Summary'}", "head": head, "cols": cols, "rows": body,
         "note": (f"Plan = effective CAPEX plan {eff.name} ({eff.plan_type}); " if eff else "No effective CAPEX plan for the FY: plan months are BE phased along the project S-curve; ")
                 + "actual = Project Finance monthly actuals; Cum. Exp. (Last FY) = Finance opening figure or the sum of earlier FY actuals."}
    if not periods:  # FY summary: single header row
        t["head"] = [[{**c, "rs": 1} for c in head[0]]]
    return model(ctx, "CAPEX Report", [t])


def r_corporate_amr(ctx: Ctx) -> dict:
    m = ctx.m
    ps = [p for p in ctx.projects if not p.plant]
    y0 = int(ctx.fy[:4])
    head = [[C("BASIC PROJECT INFORMATION", cs=4), C("APPROVAL & COST INFORMATION", cs=4), C("CAPEX / FINANCIAL TRACKING", cs=5),
             C("TENDERING & CONTRACT MILESTONES", cs=4), C("SCHEDULE & COMPLETION TRACKING", cs=3), C("STATUS", cs=2)],
            [C("SN"), C("Project Name"), C("Project Manager"), C("Executing Agency"),
             C("Sanction (No. / Date)"), C("Stage-II Approval Date"), C("Gross Cost (In Cr.)"), C("Anticipated Cost (Cr.)"),
             C(f"Expenditure incurred up to FY {y0 - 1}-{y0 % 100:02d}"), C(f"BE Current FY ({ctx.fy})"), C(f"RE Current FY ({ctx.fy})"),
             C(f"Actual Cost Incurred in FY till {ctx.label}"), C("Cumulative Cost"),
             C("LOA/LOI"), C("Effective date of Contract"), C("Schedule Month"), C("Schedule Completion"),
             C("Expected Completion Date"), C("Revised (EOT) Date"), C("Completion Date"), C("Status"), C("Delay (days)")]]
    cols = [{"fmt": "text", "w": 5}, {"fmt": "text", "w": 36}, {"fmt": "text", "w": 18}, {"fmt": "text", "w": 20}, {"fmt": "text", "w": 16},
            {"fmt": "text", "w": 11}, {"fmt": "cr", "w": 10}, {"fmt": "cr", "w": 10}, {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 10}, {"fmt": "cr", "w": 10},
            {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 10}, {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10},
            {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10}, {"fmt": "text", "w": 14}, {"fmt": "int", "w": 8}]
    body = []
    for title, test in (("Ongoing", lambda p: p.stage == R.ONGOING), ("Tendering / Pre-award", lambda p: p.stage < R.ONGOING), ("Completed", lambda p: p.stage >= R.COMPLETED)):
        sp = sorted([p for p in ps if test(p)], key=lambda x: -x.gross)
        if not sp:
            continue
        a_ = agg(sp, m)
        body.append(row(["", f"{title} ({len(sp)})", "", "", "", "", a_["cost"], "", a_["last"], round(sum(p.be for p in sp), 2), round(sum(p.re for p in sp), 2),
                         a_["exp"], a_["total"]] + [""] * 9, "group"))
        for i, p in enumerate(sp, 1):
            body.append(row([str(i), f"{p.name} ({p.no})", p.pm_name, p.agency, p.sanction, dmy(p.stage2), p.gross, p.anticipated if p.anticipated is not None else "",
                             p.opening, p.be, p.re, p.exp_fy(m), round(p.opening + p.exp_fy(m), 2), dmy(p.loa), dmy(p.start), p.schedule, dmy(p.finish),
                             dmy(p.expected), dmy(p.revised), dmy(p.completed_on) if p.stage >= R.COMPLETED else "-", p.status if p.stage >= R.ONGOING else p.stage_name,
                             p.delay_days or ""]))
    t = {"title": f"Corporate AMR Projects (gross cost ≥ ₹{ctx.threshold:g} Cr.)", "head": head, "cols": cols, "rows": body}
    return model(ctx, "Corporate AMR Master", [t])


def r_plant_amr(ctx: Ctx) -> dict:
    m = ctx.m
    ps = sorted([p for p in ctx.projects if p.plant and p.stage >= R.ONGOING], key=lambda x: (x.dept, x.name))
    head = [[C("Sl No"), C("Project Name"), C("Department"), C("Contractor Name"), C("AT / Scheme No."), C("AT (LOA) Date"), C("Schedule"),
             C("Schedule Start"), C("Schedule Finish"), C("Expected Finish Date"), C("Completion Date"), C("FY Start Classification"),
             C("Physical Progress %"), C(f"Status as on {ctx.month_end:%d-%m-%Y}"), C("Delay Days"), C("Gross Cost (Cr)"), C("BE (Cr)"), C("RE (Cr)"),
             C(f"Actual FY till {ctx.label} (Cr)"), C("EDC (Cr)"), C("IDC (Cr)"), C("Remarks")]]
    cols = [{"fmt": "text", "w": 5}, {"fmt": "text", "w": 34}, {"fmt": "text", "w": 16}, {"fmt": "text", "w": 18}, {"fmt": "text", "w": 12},
            {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10}, {"fmt": "text", "w": 10},
            {"fmt": "text", "w": 10}, {"fmt": "text", "w": 16}, {"fmt": "pct", "w": 10}, {"fmt": "text", "w": 15}, {"fmt": "int", "w": 8},
            {"fmt": "cr", "w": 10}, {"fmt": "cr", "w": 9}, {"fmt": "cr", "w": 9}, {"fmt": "cr", "w": 10}, {"fmt": "cr", "w": 8}, {"fmt": "cr", "w": 8}, {"fmt": "text", "w": 24}]
    body = []
    for i, p in enumerate(ps, 1):
        ph = phys(p, m)
        pp = ph["cum_act"] if ph else (p.plant_month.get("physical") if p.plant_month.get("physical") is not None else p.progress_manual)
        body.append(row([str(i), f"{p.name} ({p.no})", p.dept, p.agency, p.scheme_no, dmy(p.loa), p.schedule, dmy(p.start), dmy(p.finish), dmy(p.expected),
                         dmy(p.completed_on) if p.stage >= R.COMPLETED else "-", R.fy_classification(p.start, ctx.as_on)["label"], pp, p.status,
                         p.delay_days or "", p.gross, p.be, p.re, p.exp_fy(m), round(p.edc, 2), round(p.idc, 2), p.remarks]))
    if ps:
        body.append(row(["", f"Total ({len(ps)} schemes)", "", "", "", "", "", "", "", "", "", "", "", "", "", round(sum(p.gross for p in ps), 2),
                         round(sum(p.be for p in ps), 2), round(sum(p.re for p in ps), 2), round(sum(p.exp_fy(m) for p in ps), 2),
                         round(sum(p.edc for p in ps), 2), round(sum(p.idc for p in ps), 2), ""], "total"))
    counts = {}
    for p in ps:
        counts[p.status] = counts.get(p.status, 0) + 1
    t = {"title": f"Plant Level AMR Projects – Current View (gross cost below ₹{ctx.threshold:g} Cr.)", "head": head, "cols": cols, "rows": body,
         "note": "Status counts: " + ", ".join(f"{k}: {v}" for k, v in counts.items()) if counts else None}
    return model(ctx, "Plant Level AMR Register", [t])


def r_ppm_health(ctx: Ctx) -> dict:
    m = ctx.m
    from app.services import registers as REG
    ps = [p for p in ctx.projects if p.leaf and p.stage == R.ONGOING]
    ids = [p.id for p in ps]
    recs = list(ctx.db.scalars(select(PpmRecord).where(PpmRecord.organization_id == ctx.org, PpmRecord.status == "Active",
                                                       PpmRecord.project_id.in_(ids or [""])))) if ids else []
    by: dict[str, list] = {}
    for r in recs:
        by.setdefault(r.project_id, []).append(r)
    soon = ctx.month_end + timedelta(days=30)
    body = []
    for i, p in enumerate(sorted(ps, key=lambda x: -x.gross), 1):
        rs = by.get(p.id, [])
        srs = sorted([r for r in rs if r.kind == "status" and r.event_date and r.event_date <= ctx.month_end], key=lambda r: r.event_date)
        sr = srs[-1] if srs else None
        d = (sr.data or {}) if sr else {}
        risks = [r for r in rs if r.kind == "risk" and r.state != "Closed"]
        high = [r for r in risks if REG.risk_rating((r.data or {}).get("probability"), (r.data or {}).get("impact"))[1] == "High"]
        issues = [r for r in rs if r.kind == "issue" and r.state != "Resolved"]
        ms_due = [r for r in rs if r.kind == "milestone" and r.state not in ("Completed", "Cancelled")
                  and (lambda dt: dt is not None and dt <= soon)(_date((r.data or {}).get("forecast_date")) or r.event_date)]
        bud = [r for r in rs if r.kind == "budget"]
        appr = sum(f((r.data or {}).get("approved")) for r in bud)
        actl = sum(f((r.data or {}).get("actual")) for r in bud)
        ph = phys(p, m)
        body.append(row([str(i), f"{p.name} ({p.no})", p.cat, dmy(sr.event_date) if sr else "-", d.get("overall", "-"), d.get("schedule_rag", "-"),
                         d.get("cost_rag", "-"), ph["cum_plan"] if ph else "", ph["cum_act"] if ph else p.progress_manual, p.status,
                         len(risks), len(high), len(issues), len(ms_due), round(appr / 1e7, 2) if appr else "", round(actl / 1e7, 2) if actl else "",
                         p.exp_fy(m)]))
    head = [[C("SN"), C("Project"), C("Category"), C("Latest Status Report"), C("Overall"), C("Schedule"), C("Cost"), C("Planned %"), C("Actual %"),
             C("Schedule status"), C("Open risks"), C("High risks"), C("Open issues"), C("Milestones due (30 d)"), C("PPM budget approved (Cr)"),
             C("PPM budget spent (Cr)"), C(f"CAPEX actual FY till {ctx.label} (Cr)")]]
    cols = [{"fmt": "text", "w": 5}, {"fmt": "text", "w": 38}, {"fmt": "text", "w": 15}, {"fmt": "text", "w": 11}, {"fmt": "text", "w": 9}, {"fmt": "text", "w": 9},
            {"fmt": "text", "w": 9}, {"fmt": "pct", "w": 10}, {"fmt": "pct", "w": 10}, {"fmt": "text", "w": 14}, {"fmt": "int", "w": 8}, {"fmt": "int", "w": 8},
            {"fmt": "int", "w": 8}, {"fmt": "int", "w": 10}, {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 11}, {"fmt": "cr", "w": 11}]
    t = {"title": "Project Health", "head": head, "cols": cols, "rows": body,
         "note": "RAG from the latest PPM status report up to the month end; physical % from S-Curve + DPR; CAPEX actual from Project Finance."}
    return model(ctx, "PPM Project Health Report", [t])


def _date(v) -> date | None:
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def build(ctx: Ctx, key: str, project_id: str | None = None, view: str = "monthly") -> dict:
    if key not in CATALOG_KEYS:
        raise HTTPException(404, "Unknown report")
    fn = {
        "mos-capex": lambda: r_mos(ctx), "physical-financial": lambda: r_physical_financial(ctx), "capex-pmc": lambda: r_capex_pmc(ctx),
        "weekly": lambda: r_weekly(ctx, project_id), "physical-pmc": lambda: r_physical_pmc(ctx, project_id),
        "progress-summary": lambda: r_progress_summary(ctx), "dpr-summary": lambda: r_dpr_summary(ctx, project_id),
        "dpr-daily": lambda: r_dpr_daily(ctx, project_id), "capex-report": lambda: r_capex(ctx, view),
        "corporate-amr": lambda: r_corporate_amr(ctx), "plant-amr": lambda: r_plant_amr(ctx),
    }[key]
    out = fn()
    out["key"] = key
    return out
