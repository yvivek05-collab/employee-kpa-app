"""Project Finance module (2026-11-20): CAPEX actuals.

* Every Ongoing project (Project MM / Monitoring stage "Ongoing", not dropped) is listed, plus two Capital Spares lines.
* Finance enters the monthly actual expenditure (₹ crore) for the financial year, April … March.
* A month locks 4 days after it ends (e.g. April locks on 5 May); months not yet started cannot be filled.
  Admin may still correct a locked month. Every save is audited.
* Project actuals are written to pm_capex_actuals / pm_capex — the records Project Monitoring → CAPEX shows,
  so Finance's figures appear there against each project (Monitoring no longer enters actuals itself).
Access: Admin, or a role given Project Finance rights on Project Finance → Admin.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from app.api.v1.auth import ok
from app.core.permissions import current_user, scopes
from app.db.session import get_db
from app.models import FinCapitalSpare, Organization, Permission, PmCapex, PmCapexActual, PmProject, Project, Role, RolePermission
from app.schemas.foundation import Input
from app.services import performance
from app.services import monitoring_rules as R
from app.services.audit import record as audit

router = APIRouter(prefix="/finance", tags=["Project Finance"])
CODES = ["finance.capex.view", "finance.capex.edit"]
LOCK_DAYS = 4
SPARES = {1: "Capital Spares – 1", 2: "Capital Spares – 2"}
f = lambda v: float(v or 0)  # noqa: E731
D = lambda v: Decimal(str(round(v, 4)))  # noqa: E731


class FinAccess:
    def __init__(self, db, user):
        self.user, self.id, self.name, self.org = user, user.id, user.full_name, user.organization_id
        self.admin = bool(user.is_super_admin) or "organization" in scopes(user, "admin.users")
        own = {p.permission.code for g in user.grants for p in g.role.permissions if p.permission.code in CODES}
        self.codes = set(CODES) if self.admin else own
        self.today = performance.today(db, user)

    @property
    def can_edit(self) -> bool:
        return self.admin or "finance.capex.edit" in self.codes


def access(user=Depends(current_user), db=Depends(get_db, scope="function")) -> FinAccess:
    org = db.get(Organization, user.organization_id)
    if org and (org.modules or {}).get("project_finance", True) is False and not user.is_super_admin:
        raise HTTPException(403, "The Project Finance module is not enabled for your company")
    a = FinAccess(db, user)
    if not a.codes:
        raise HTTPException(403, "Project Finance has not been allocated to you. Ask Admin for access.")
    return a


def month_end(fy: str, m: int) -> date:
    start = R.fy_month_start(fy, m)
    nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def month_state(fy: str, m: int, today: date) -> dict:
    """open / future / locked, and the day the month locks (4 days after it ends)."""
    lock_on = month_end(fy, m) + timedelta(days=LOCK_DAYS + 1)
    if R.fy_month_start(fy, m) > today:
        state = "future"
    elif today >= lock_on:
        state = "locked"
    else:
        state = "open"
    return {"label": R.fy_month_label(fy, m), "state": state, "locks_on": lock_on.isoformat()}


def blocked_months(a: FinAccess, fy: str) -> set[int]:
    """Months this user cannot change: future months always; locked months unless Admin."""
    out = set()
    for m in range(12):
        s = month_state(fy, m, a.today)["state"]
        if s == "future" or (s == "locked" and not a.admin):
            out.add(m)
    return out


def ongoing(db, org) -> list[tuple[Project, PmProject]]:
    return [(p, m) for p, m in db.execute(
        select(Project, PmProject).join(PmProject, PmProject.project_id == Project.id)
        .where(Project.organization_id == org, Project.is_active.is_(True), PmProject.dropped.is_(False), PmProject.stage == R.ONGOING)
        .order_by(PmProject.project_no)).all()]


def payload(db, a: FinAccess, fy: str) -> dict:
    from app.api.v1.monitoring import materialize, approval_map, display_no, gross_cost_cr, settings_of
    materialize(db, a.org, a.today)
    pairs = ongoing(db, a.org)
    ids = [p.id for p, _ in pairs]
    vals = approval_map(db, ids)
    threshold = float(settings_of(db, a.org).amr_threshold)
    actual: dict[str, list[float]] = {}
    for r in db.scalars(select(PmCapexActual).where(PmCapexActual.fy == fy, PmCapexActual.project_id.in_(ids or [""]))):
        actual.setdefault(r.project_id, [0.0] * 12)[r.m] = f(r.amount)
    plans = {c.project_id: c for c in db.scalars(select(PmCapex).where(PmCapex.fy == fy, PmCapex.project_id.in_(ids or [""])))}
    earlier = opening_derived(db, ids, fy)
    from app.services.monitoring_capex import DEFAULT_SCHEMES, scheme_group
    from app.api.v1.monitoring import project_amr_category
    rows = []
    for p, m in pairs:
        months = actual.get(p.id, [0.0] * 12)
        gross = gross_cost_cr(p, vals.get(p.id, {}))[0]
        c = plans.get(p.id)
        stored = c.opening if c is not None else None
        rows.append({"key": p.id, "group": scheme_group(p, m, {"category": project_amr_category(p, m, vals.get(p.id, {}), threshold)}), "kind": "project", "code": display_no(p, m), "name": p.name, "amr": project_amr_category(p, m, vals.get(p.id, {}), threshold),
                     "gross_cost": round(gross, 4), "be": f(c.be) if c else 0.0, "re": f(c.re) if c else 0.0,
                     "opening": f(stored) if stored is not None else round(earlier.get(p.id, 0.0), 4), "openingSet": stored is not None,
                     "months": months, "total": round(sum(months), 4)})
    spares = {s.slot: s for s in db.scalars(select(FinCapitalSpare).where(FinCapitalSpare.organization_id == a.org, FinCapitalSpare.fy == fy))}
    for slot, default in SPARES.items():
        s = spares.get(slot)
        months = ([f(x) for x in (s.months or [])] + [0.0] * 12)[:12] if s else [0.0] * 12
        rows.append({"key": f"spares:{slot}", "group": "C", "kind": "spares", "code": "", "name": s.name if s else default, "amr": "",
                     "gross_cost": None, "be": None, "re": None, "opening": None, "openingSet": False,
                     "months": months, "total": round(sum(months), 4)})
    blocked = blocked_months(a, fy)
    this = R.fy_short(a.today)
    y0 = int(this[:4])
    fys = sorted({f"{y}-{(y + 1) % 100:02d}" for y in range(y0 - 3, y0 + 1)} | {fy})
    return {"schemeGroups": [{"key": k, "parent": parent, "label": label} for k, parent, label in DEFAULT_SCHEMES], "fy": fy, "fys": fys, "months": [month_state(fy, m, a.today) for m in range(12)], "rows": rows,
            "monthly": [round(sum(r["months"][m] for r in rows), 4) for m in range(12)],
            "total": round(sum(r["total"] for r in rows), 4), "lockDays": LOCK_DAYS,
            "blocked": sorted(blocked), "canEdit": a.can_edit, "admin": a.admin, "openingLocked": opening_locked(a, fy)}


def opening_derived(db, ids: list[str], fy: str) -> dict[str, float]:
    """Expenditure up to the previous FY from the actuals recorded for earlier FYs."""
    out: dict[str, float] = {}
    if not ids:
        return out
    for c in db.scalars(select(PmCapex).where(PmCapex.project_id.in_(ids), PmCapex.fy < fy).order_by(PmCapex.fy)):
        if c.opening is not None:
            out[c.project_id] = f(c.opening)
        out[c.project_id] = round(out.get(c.project_id, 0.0) + f(c.actual), 4)
    return out


def opening_locked(a: FinAccess, fy: str) -> bool:
    """The opening figure can be changed until April of the FY locks (Admin always)."""
    return not a.admin and month_state(fy, 0, a.today)["state"] == "locked"


@router.get("/capex")
def get_capex(fy: str | None = None, a: FinAccess = Depends(access), db=Depends(get_db, scope="function")):
    return ok(payload(db, a, fy or R.fy_short(a.today)))


class CapexIn(Input):
    fy: str = Field(pattern=r"^\d{4}-\d{2}$")
    key: str = Field(min_length=1, max_length=40)  # project id, or spares:1 / spares:2
    months: list[float] = Field(min_length=12, max_length=12)
    name: str | None = Field(default=None, max_length=120)  # Capital Spares line name
    opening: float | None = Field(default=None, ge=0)  # expenditure up to the previous FY (projects)


@router.put("/capex")
def save_capex(body: CapexIn, request: Request, a: FinAccess = Depends(access), db=Depends(get_db, scope="function")):
    if not a.can_edit:
        raise HTTPException(403, "Your role can view Project Finance but not enter actuals")
    performance.lock(db, a.user)
    if any(v < 0 for v in body.months):
        raise HTTPException(422, "Amounts cannot be negative")
    if R.fy_start(body.fy) > a.today:
        raise HTTPException(422, "Actuals cannot be entered for a future financial year")
    blocked = blocked_months(a, body.fy)

    def check(old: list[float]):
        for m in blocked:
            if round(body.months[m], 4) != round(old[m], 4):
                st = month_state(body.fy, m, a.today)
                why = "has not started yet" if st["state"] == "future" else f"is locked (locked on {st['locks_on']}, {LOCK_DAYS} days after month end)"
                raise HTTPException(403, f"{st['label']} {why}")

    if body.key.startswith("spares:"):
        slot = int(body.key.split(":", 1)[1]) if body.key.split(":", 1)[1].isdigit() else 0
        if slot not in SPARES:
            raise HTTPException(404, "Unknown Capital Spares line")
        row = db.get(FinCapitalSpare, (a.org, body.fy, slot))
        old = ([f(x) for x in (row.months or [])] + [0.0] * 12)[:12] if row else [0.0] * 12
        check(old)
        if not row:
            row = FinCapitalSpare(organization_id=a.org, fy=body.fy, slot=slot, name=SPARES[slot], months=[0.0] * 12)
            db.add(row)
        old_name = row.name
        if body.name is not None and body.name.strip():
            row.name = body.name.strip()
        row.months = [round(v, 4) for v in body.months]
        row.updated_by = a.name
        db.flush()
        audit(db, request, a.user, "finance.capital_spares_saved", a.user,
              old={"fy": body.fy, "slot": slot, "name": old_name, "months": old},
              new={"fy": body.fy, "slot": slot, "name": row.name, "months": row.months})
        label = row.name
    else:
        p, pm = db.get(Project, body.key), db.get(PmProject, body.key)
        if not p or not pm or p.organization_id != a.org or not p.is_active:
            raise HTTPException(404, "Project not found")
        if pm.dropped or pm.stage != R.ONGOING:
            raise HTTPException(409, "Actuals are entered only for Ongoing projects")
        rows = {r.m: r for r in db.scalars(select(PmCapexActual).where(PmCapexActual.project_id == p.id, PmCapexActual.fy == body.fy))}
        old = [0.0] * 12
        for m, r in rows.items():
            old[m] = f(r.amount)
        check(old)
        for m, v in enumerate(body.months):
            r = rows.get(m) or PmCapexActual(project_id=p.id, fy=body.fy, m=m)
            db.add(r)
            r.amount, r.updated_by = D(v), f"{a.name} (Finance)"
        summary = db.get(PmCapex, (p.id, body.fy)) or PmCapex(project_id=p.id, fy=body.fy, be=Decimal(0), re=Decimal(0), actual=Decimal(0))
        db.add(summary)
        summary.actual = D(sum(body.months))
        old_opening = f(summary.opening) if summary.opening is not None else None
        if body.opening is not None and (old_opening is None or round(body.opening, 4) != round(old_opening, 4)):
            if opening_locked(a, body.fy):
                raise HTTPException(403, f"Expenditure up to the previous FY is locked for FY {body.fy} (April has locked); ask Admin")
            summary.opening = D(body.opening)
        db.flush()
        audit(db, request, a.user, "finance.capex_actuals_saved", p, old={"fy": body.fy, "months": old, "opening": old_opening},
              new={"fy": body.fy, "months": [round(v, 4) for v in body.months], "project_no": pm.project_no,
                   "opening": f(summary.opening) if summary.opening is not None else None})
        label = p.name
    return ok(payload(db, a, body.fy), f"Actuals saved: {label}")


# ------------------------------------------------------------------ module admin: role rights
class CodesIn(Input):
    codes: list[str] = Field(max_length=10)


@router.get("/permissions")
def permissions(a: FinAccess = Depends(access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Only a company administrator can manage module access")
    roles = [{"id": r.id, "name": r.name, "codes": sorted(p.permission.code for p in r.permissions if p.permission.code in CODES)}
             for r in db.scalars(select(Role).where(Role.organization_id == a.org).order_by(Role.name))]
    return ok({"codes": CODES, "roles": roles})


@router.put("/permissions/{role_id}")
def set_permissions(role_id: str, body: CodesIn, request: Request, a: FinAccess = Depends(access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Only a company administrator can manage module access")
    role = db.get(Role, role_id)
    if not role or role.organization_id != a.org:
        raise HTTPException(404, "Role not found")
    wanted = set(body.codes)
    if wanted - set(CODES):
        raise HTTPException(422, "Unknown permission")
    if "finance.capex.edit" in wanted:
        wanted.add("finance.capex.view")
    perms = {p.code: p for p in db.scalars(select(Permission).where(Permission.code.in_(CODES)))}
    for c in wanted - set(perms):
        perms[c] = Permission(code=c)
        db.add(perms[c])
    db.flush()
    current = {p.permission.code: p for p in role.permissions if p.permission.code in CODES}
    for c, link in current.items():
        if c not in wanted:
            db.delete(link)
    for c in wanted - set(current):
        db.add(RolePermission(role_id=role.id, permission_id=perms[c].id))
    db.flush()
    audit(db, request, a.user, "finance.permissions_saved", role, old={"codes": sorted(current)}, new={"codes": sorted(wanted)})
    return ok({"id": role.id, "codes": sorted(wanted)}, f"Project Finance access saved for {role.name}")
