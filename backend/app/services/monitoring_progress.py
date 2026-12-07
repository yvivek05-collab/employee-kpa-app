"""Physical progress from S-Curve plans and Daily Progress actuals (draft progress.py).

Progress of an activity = (actual till last FY + DPR actuals this FY) / scope, capped at 100%.
Project progress = Σ weight × activity progress (weights total 100%).
Planned progress uses actual till last FY + month-wise planned quantities up to the date
(the current month is pro-rated by day).
"""
from __future__ import annotations

import calendar
from datetime import date
from sqlalchemy import select, func
from app.models import PmScurvePlan, PmPlanActivity, PmDprActual, PmDprEntry
from app.services import monitoring_rules as R

f = lambda v: float(v or 0)  # noqa: E731


def _frac_through(fy: str, on: date) -> list[float]:
    out = []
    for m in range(12):
        s = R.fy_month_start(fy, m)
        days = calendar.monthrange(s.year, s.month)[1]
        if on < s:
            out.append(0.0)
        elif on.year == s.year and on.month == s.month:
            out.append(on.day / days)
        else:
            out.append(1.0)
    return out


def months_of(a: PmPlanActivity) -> list[float]:
    m = [float(x or 0) for x in (a.months or [])]
    return (m + [0.0] * 12)[:12]


def plan_stats(db, plan_ids: list[str], as_on: date, *, actual_through: date | None = None) -> dict[str, dict]:
    if not plan_ids:
        return {}
    plans = {p.id: p for p in db.scalars(select(PmScurvePlan).where(PmScurvePlan.id.in_(plan_ids)))}
    acts = list(db.scalars(select(PmPlanActivity).where(PmPlanActivity.plan_id.in_(plan_ids)).order_by(PmPlanActivity.sort)))
    actual: dict[str, list[float]] = {a.id: [0.0] * 12 for a in acts}
    # Actuals follow the activity lineage, so revisions keep the DPR history of earlier versions.
    by_lineage: dict[tuple, list[str]] = {}
    for a in acts:
        p = plans[a.plan_id]
        by_lineage.setdefault((p.fy, p.project_id, a.lineage or a.id), []).append(a.id)
    lineages = sorted({k[2] for k in by_lineage})
    if lineages:
        lin = func.coalesce(PmPlanActivity.lineage, PmPlanActivity.id)
        q = (select(lin, PmDprEntry.on_date, PmDprEntry.project_id, PmDprActual.qty)
             .join(PmDprEntry, PmDprEntry.id == PmDprActual.entry_id)
             .join(PmPlanActivity, PmPlanActivity.id == PmDprActual.activity_id)
             .where(lin.in_(lineages)))
        if actual_through is not None:
            q = q.where(PmDprEntry.on_date <= actual_through)
        for ln, d, project_id, qty in db.execute(q):
            for aid in by_lineage.get((R.fy_of(d), project_id, ln), []):
                actual[aid][R.month_index(d)] += f(qty)
    out = {}
    for pid, plan in plans.items():
        fy = plan.fy
        frac = _frac_through(fy, as_on)
        rows, plan_cum, act_cum = [], [0.0] * 12, [0.0] * 12
        planned_now = actual_now = 0.0
        p_acts = [a for a in acts if a.plan_id == pid]
        for a in p_acts:
            scope, w, atl = f(a.scope_qty), f(a.weight), f(a.actual_till_last_fy)
            pm, am = months_of(a), actual[a.id]
            cum_p = cum_a = atl
            for m in range(12):
                cum_p += pm[m]
                cum_a += am[m]
                if scope:
                    plan_cum[m] += w * min(cum_p / scope, 1.0)
                    act_cum[m] += w * min(cum_a / scope, 1.0)
            planned_td = atl + sum(pm[m] * frac[m] for m in range(12))
            actual_fy = sum(am)
            pct_p = min(planned_td / scope, 1.0) * 100 if scope else 0.0
            pct_a = min((atl + actual_fy) / scope, 1.0) * 100 if scope else 0.0
            planned_now += w * pct_p / 100
            actual_now += w * pct_a / 100
            rows.append({"id": a.id, "grp": a.grp, "name": a.name, "uom": a.uom, "scope_qty": scope, "weight": w,
                         "actual_till_last_fy": atl, "appendix_id": a.appendix_id, "lineage": a.lineage,
                         "months": pm, "actual_months": am, "planned_fy": sum(pm), "actual_fy": actual_fy,
                         "cum_plan_to_date": planned_td, "cum_actual": atl + actual_fy, "balance": scope - atl - sum(pm),
                         "pct_planned": round(pct_p, 2), "pct_actual": round(pct_a, 2)})
        cur = R.month_index(as_on) if R.fy_start(fy) <= as_on <= R.fy_end(fy) else (11 if as_on > R.fy_end(fy) else -1)
        monthly = [{"m": m, "label": R.fy_month_label(fy, m), "plan": round(plan_cum[m], 2),
                    "actual": round(act_cum[m], 2) if m <= cur else None} for m in range(12)]
        out[pid] = {"plan": plan, "fy": fy, "activities": rows, "planned": round(planned_now, 2),
                    "actual": round(actual_now, 2), "monthly": monthly,
                    "total_weight": round(sum(f(a.weight) for a in p_acts), 4)}
    return out


def active_plan_ids(db, fy: str, project_ids: list[str] | None = None) -> dict[str, str]:
    q = select(PmScurvePlan.project_id, PmScurvePlan.id).where(
        PmScurvePlan.fy == fy, PmScurvePlan.active.is_(True), PmScurvePlan.status == "published")
    if project_ids is not None:
        if not project_ids:
            return {}
        q = q.where(PmScurvePlan.project_id.in_(project_ids))
    return dict(db.execute(q).all())


def project_progress(db, fy: str, project_ids: list[str] | None, as_on: date) -> dict[str, dict]:
    """project_id -> {plan_id, plan_name, planned, actual, monthly} for projects with an active plan."""
    ap = active_plan_ids(db, fy, project_ids)
    stats = plan_stats(db, list(ap.values()), as_on)
    return {proj: {"plan_id": plid, "plan_name": stats[plid]["plan"].name, "planned": stats[plid]["planned"],
                   "actual": stats[plid]["actual"], "monthly": stats[plid]["monthly"]}
            for proj, plid in ap.items() if plid in stats}


def has_published_plan(db, project_id: str) -> bool:
    return db.scalar(select(PmScurvePlan.id).where(PmScurvePlan.project_id == project_id,
                                                   PmScurvePlan.status == "published").limit(1)) is not None
