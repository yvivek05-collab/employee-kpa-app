"""CAPEX helpers shared by the monitoring APIs (no API imports, to avoid cycles)."""
from __future__ import annotations

from decimal import Decimal
from sqlalchemy import select
from app.models import PmCapex, PmCapexActual
from app.services import monitoring_rules as R

D = lambda v: Decimal(str(round(v, 4)))  # noqa: E731


def seed_project_capex(db, project_id: str, cost_cr: float, start, finish) -> None:
    """Phase the registered cost over the project's financial years (BE = RE), as the draft does
    at registration. Existing FY rows are kept; missing FYs are added."""
    if not start or not finish or finish <= start:
        return
    have = set(db.scalars(select(PmCapex.fy).where(PmCapex.project_id == project_id)))
    for fy, amount in R.phase_budget(cost_cr, start, finish).items():
        if fy not in have:
            db.add(PmCapex(project_id=project_id, fy=fy, be=D(amount), re=D(amount), actual=Decimal(0)))
    db.flush()


def capex_map(db, project_ids) -> dict[str, dict[str, dict]]:
    """project_id -> fy -> {be, re, actual}."""
    out: dict = {}
    if not project_ids:
        return out
    for c in db.scalars(select(PmCapex).where(PmCapex.project_id.in_(project_ids))):
        out.setdefault(c.project_id, {})[c.fy] = {"be": float(c.be or 0), "re": float(c.re or 0), "actual": float(c.actual or 0)}
    return out


def actual_months(db, project_ids, fy) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    if not project_ids:
        return out
    for r in db.scalars(select(PmCapexActual).where(PmCapexActual.project_id.in_(project_ids), PmCapexActual.fy == fy)):
        out.setdefault(r.project_id, [0.0] * 12)[r.m] = float(r.amount or 0)
    return out
