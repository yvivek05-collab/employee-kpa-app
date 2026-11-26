"""KPA Target Sheet -> employees' monthly targets (2026-11-26).

The Target Sheet (Target Management) stores one Apr..Mar row per KPA. Employees see and report
against monthly_performance rows, so every saved sheet value is copied onto the monthly row of each
employee KPA line of that KPA for the month. Rules:
* Role–KPA–Target Master lines and Project-Manager lines keep their own targets (never overwritten).
* Submitted / approved / locked months and approved (locked) targets are never changed.
* A month already holding a different, manually set target is left alone; a month still holding the
  previous sheet value (or no target) follows the sheet.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import or_, select

from app.models import (AppraisalPeriod, Employee, EmployeeBusinessRole, EmployeeKpaPlan, KpaFyTarget,
                        MonthlyPerformance)

LOCKED = ("Submitted", "Resubmitted", "Under Review", "Approved", "Locked")


def fmt(value) -> str | None:
    if value is None or value == "":
        return None
    try:
        d = Decimal(str(value))
    except InvalidOperation:
        return str(value)
    text = format(d, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def month_index(period: AppraisalPeriod) -> int:
    """Apr = 0 .. Mar = 11."""
    return (period.start_date.month + 8) % 12


def apply(db, organization_id, cycle, actor_id, kpa_ids=None, employee_id=None, previous=None) -> int:
    """Copy sheet values to monthly targets. previous: {kpa_id: old 12-value list} to replace earlier
    sheet values. Returns the number of monthly rows created or changed."""
    from app.services.role_targets import master_managed
    q = select(KpaFyTarget).where(KpaFyTarget.organization_id == organization_id, KpaFyTarget.cycle_id == cycle.id)
    if kpa_ids is not None:
        if not kpa_ids:
            return 0
        q = q.where(KpaFyTarget.kpa_id.in_(list(kpa_ids)))
    sheets = {t.kpa_id: t for t in db.scalars(q) if t.months and any(v is not None for v in t.months)}
    if not sheets:
        return 0
    periods = list(db.scalars(select(AppraisalPeriod).where(AppraisalPeriod.cycle_id == cycle.id).order_by(AppraisalPeriod.start_date)))
    pq = (select(EmployeeKpaPlan).join(EmployeeBusinessRole, EmployeeKpaPlan.assignment_id == EmployeeBusinessRole.id)
          .join(Employee, EmployeeKpaPlan.employee_id == Employee.id)
          .where(EmployeeKpaPlan.organization_id == organization_id, EmployeeKpaPlan.kpa_id.in_(list(sheets)),
                 Employee.deleted_at.is_(None),
                 or_(EmployeeBusinessRole.source.is_(None), EmployeeBusinessRole.source != "pm"),
                 EmployeeKpaPlan.effective_from <= cycle.end_date,
                 or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= cycle.start_date)))
    if employee_id:
        pq = pq.where(EmployeeKpaPlan.employee_id == employee_id)
    plans = list(db.scalars(pq))
    if not plans:
        return 0
    existing = {}
    ids = [p.id for p in plans]
    for start in range(0, len(ids), 500):
        for row in db.scalars(select(MonthlyPerformance).where(MonthlyPerformance.plan_id.in_(ids[start:start + 500]),
                                                               MonthlyPerformance.period_id.in_([p.id for p in periods]))):
            existing[(row.plan_id, row.period_id)] = row
    changed = 0
    for plan in plans:
        if master_managed(db, plan.id, cycle.id):
            continue  # Role–KPA–Target Master owns this line's targets
        months = list(sheets[plan.kpa_id].months) + [None] * 12
        old = list((previous or {}).get(plan.kpa_id) or []) + [None] * 12
        for period in periods:
            if period.end_date < plan.effective_from or (plan.effective_to and period.start_date > plan.effective_to):
                continue
            index = month_index(period)
            value, before = fmt(months[index]), fmt(old[index])
            row = existing.get((plan.id, period.id))
            if row is None:
                if value is None or (plan.effective_to is not None and plan.effective_to < date.today()):
                    continue  # ended lines get no new rows (they stay hidden on year screens)
                db.add(MonthlyPerformance(organization_id=organization_id, employee_id=plan.employee_id, plan_id=plan.id,
                                          period_id=period.id, target=value, created_by=actor_id, updated_by=actor_id))
                changed += 1
                continue
            if row.workflow_status in LOCKED or row.target_locked or row.target == value:
                continue
            if row.target in (None, "") or (before is not None and row.target == before):
                if value is None and row.actual is not None:
                    continue  # keep the target an actual was reported against
                row.target, row.updated_by = value, actor_id
                changed += 1
    db.flush()
    return changed
