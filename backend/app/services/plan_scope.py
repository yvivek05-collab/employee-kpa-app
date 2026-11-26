"""Which employee KPA lines belong on financial-year screens (2026-11-26).

Role changes can leave short-lived KPA lines behind (for example a line that started and ended on
the same day while roles were being corrected). Year-wide screens (Annual Review, My Targets, team
targets, weightages, dashboards, annual matrix) listed every line touching the year, so such an
employee showed the same KPA several times. A line is left out when it has already ended and never
held a target, an actual or a workflow step: nothing was ever reported against it. Lines with data
stay, so genuine history of an earlier role is still shown.
"""
from __future__ import annotations

from sqlalchemy import or_, select

from app.models import MonthlyPerformance


def empty_ended_ids(db, plans, today) -> set[str]:
    """plans: EmployeeKpaPlan objects or serialized rows ({'id', 'effective_to': 'YYYY-MM-DD'})."""
    ended = []
    for p in plans:
        if isinstance(p, dict):
            end = p.get("effective_to")
            if end and str(end)[:10] < str(today):
                ended.append(p["id"])
        elif p.effective_to is not None and p.effective_to < today:
            ended.append(p.id)
    if not ended:
        return set()
    used = set()
    for start in range(0, len(ended), 500):
        used |= set(db.scalars(select(MonthlyPerformance.plan_id).where(
            MonthlyPerformance.plan_id.in_(ended[start:start + 500]),
            or_(MonthlyPerformance.actual.is_not(None), MonthlyPerformance.target.is_not(None),
                MonthlyPerformance.workflow_status != "Not Started"))))
    return set(ended) - used


def year_plans(db, user, plans):
    """Drop ended lines that never held data. `plans` are EmployeeKpaPlan objects."""
    from app.services import performance as perf
    plans = list(plans)
    dead = empty_ended_ids(db, plans, perf.today(db, user))
    return [p for p in plans if p.id not in dead]
