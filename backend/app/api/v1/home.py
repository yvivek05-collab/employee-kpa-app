"""Company home: module allocation and the personal (employee) dashboard.

* Admin (company administrator / Super Admin) has every module.
* Employee Appraisal is open to every employee.
* Project Monitoring: roles given Project Monitoring access (pm.* rights).
* Project MM: roles given A/T Register access (mm.* rights) and staff of the Project MM departments.
* Project Finance: administrators only until the module is built.
Admin allocates modules to roles in Administration → Module Access; roles are given to employees
in Users & Roles. The personal dashboard shows only what the employee's modules, role and
reporting position make relevant."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select, func, or_
from app.api.v1.auth import ok
from app.core.permissions import current_user, scopes
from app.db.session import get_db
from app.models import (
    Employee, MmAtRecord, Permission, PmProject, Project, ProjectAssignment, Role, RolePermission, UserRole,
)
from app.schemas.foundation import Input
from app.services import monitoring_rules as R
from app.services.audit import record as audit

router = APIRouter(prefix="/home", tags=["Home"])
MODULE_LABELS = {"appraisal": "Employee Appraisal", "project_monitoring": "Project Monitoring", "project_mm": "Project MM",
                 "project_ppm": "Project PPM", "project_safety": "Safety", "project_finance": "Project Finance"}


def is_admin(user) -> bool:
    return bool(user.is_super_admin) or "organization" in scopes(user, "admin.users")


def allowed_modules(db, user) -> dict[str, bool]:
    from app.api.v1.mm import MmAccess
    admin = is_admin(user)
    codes = {p.permission.code for g in user.grants for p in g.role.permissions}
    return {"appraisal": True,
            "project_monitoring": admin or any(c.startswith("pm.") for c in codes) or is_planner(db, user),
            "project_mm": admin or MmAccess(db, user).can_open,
            # Allocated by Admin (Module Access or the module's own Admin page).
            "project_ppm": admin or any(c.startswith("ppm.reg.") for c in codes),
            "project_safety": admin or any(c.startswith("safety.reg.") for c in codes),
            "project_finance": admin or any(c.startswith("finance.capex.") for c in codes)}


@router.get("/summary")
def summary(user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Personal dashboard: allocated modules, the employee's projects, pending actions, team size."""
    from app.services import performance
    today = performance.today(db, user)
    org = user.organization_id
    mods = allowed_modules(db, user)
    company = db.get(__import__("app.models", fromlist=["Organization"]).Organization, org)
    switched = (company.modules or {}) if company else {}
    mods = {k: v and switched.get(k, True) is not False for k, v in mods.items()}
    emp = db.get(Employee, user.employee_id) if user.employee_id else None
    # My projects: manager / head / SPOC, or an active assignment (all lifecycle stages).
    projects = []
    if emp:
        ids = set(db.scalars(select(Project.id).where(Project.organization_id == org, Project.is_active.is_(True),
                                                      or_(Project.manager_id == emp.id, Project.head_id == emp.id, Project.spoc_id == emp.id))))
        ids |= set(db.scalars(select(ProjectAssignment.project_id).where(
            ProjectAssignment.employee_id == emp.id, ProjectAssignment.status == "Active", ProjectAssignment.effective_from <= today,
            or_(ProjectAssignment.effective_to.is_(None), ProjectAssignment.effective_to >= today))))
        if ids:
            from app.api.v1.monitoring import materialize
            from app.services.monitoring_progress import project_progress
            materialize(db, org, today)
            plans = project_progress(db, R.fy_short(today), list(ids), today)
            for p, m in db.execute(select(Project, PmProject).outerjoin(PmProject, PmProject.project_id == Project.id)
                                   .where(Project.id.in_(ids), Project.is_active.is_(True)).order_by(Project.name)).all():
                stage = m.stage if m else R.REGISTRATION
                status, delay = R.delay_status(stage, bool(m and m.dropped), p.start_date, p.planned_completion_date, m.expected_finish if m else None, today)
                plan = plans.get(p.id)
                projects.append({"id": p.id, "code": m.business_no if m else "", "name": p.name, "stage": "Project Dropped" if m and m.dropped else R.STAGES[stage],
                                 "ongoing": stage >= R.ONGOING, "role": "Project Manager" if p.manager_id == emp.id else "Team",
                                 "progress": round(plan["actual"] if plan else float(m.progress or 0) if m else 0, 1), "status": status, "delay_days": delay,
                                 "start": p.start_date.isoformat() if p.start_date else None,
                                 "finish": p.planned_completion_date.isoformat() if p.planned_completion_date else None})
    # Pending actions from the allocated modules.
    actions = []
    if mods["project_monitoring"]:
        from app.api.v1.monitoring import Access
        from app.api.v1.monitoring_comms import notifications
        a = Access(db, user)
        if a.codes:
            for i in notifications(a, db)["data"]["items"]:
                actions.append({"module": "Project Monitoring", "title": i["title"], "detail": i["detail"], "route": i["route"], "priority": i["priority"]})
    if mods["project_mm"]:
        from app.api.v1.mm import MmAccess
        ma = MmAccess(db, user)
        mine = list(db.scalars(select(MmAtRecord).where(ma.visible(), MmAtRecord.status == "Active")))
        pending = [r for r in mine if not (r.at_no and r.at_date)]
        overdue = [r for r in mine if r.delivery_date and r.delivery_date < today]
        if pending:
            actions.append({"module": "Project MM", "title": f"{len(pending)} A/T record(s) pending", "detail": "A/T No. or A/T Date not entered",
                            "route": "/mm/register", "priority": 2})
        if overdue:
            actions.append({"module": "Project MM", "title": f"{len(overdue)} delivery / contract validity date(s) overdue",
                            "detail": "Validity date has passed", "route": "/mm", "priority": 1})
    actions.sort(key=lambda x: x["priority"])
    team = 0
    if emp:
        team = db.scalar(select(func.count()).select_from(Employee).where(Employee.organization_id == org, Employee.reporting_officer_id == emp.id,
                                                                          Employee.deleted_at.is_(None))) if hasattr(Employee, "reporting_officer_id") else 0
    return ok({"modules": mods, "admin": is_admin(user), "name": user.full_name,
               "designation": emp.designation if emp and hasattr(emp, "designation") else None,
               "roles": sorted({g.role.name for g in user.grants}), "projects": projects, "actions": actions[:40], "team": team or 0})


# ------------------------------------------------------------------ Administration → Module Access
def _templates():
    from app.api.v1.mm import TEMPLATES as MM_T, CODES as MM_CODES
    from app.services import registers as REG
    return {"project_monitoring": (R.ROLE_TEMPLATES, "pm."), "project_mm": (MM_T, "mm."),
            "project_ppm": (REG.templates("ppm"), "ppm.reg."), "project_safety": (REG.templates("safety"), "safety.reg."),
            # Project Finance (2026-11-20): view the CAPEX actuals, or enter them.
            "project_finance": ({"View": ["finance.capex.view"], "Enter CAPEX actuals": ["finance.capex.view", "finance.capex.edit"]}, "finance.capex.")}, MM_CODES


def _match(codes: set[str], templates: dict) -> str:
    if not codes:
        return "No access"
    for name, t in templates.items():
        if set(t) == codes:
            return name
    return "Custom"


@router.get("/module-access")
def module_access(user=Depends(current_user), db=Depends(get_db, scope="function")):
    if not is_admin(user):
        raise HTTPException(403, "Only a company administrator can allocate modules")
    tpl, _ = _templates()
    roles = []
    for r in db.scalars(select(Role).where(Role.organization_id == user.organization_id).order_by(Role.name)):
        codes = {p.permission.code for p in r.permissions}
        users = db.scalar(select(func.count()).select_from(UserRole).where(UserRole.role_id == r.id)) or 0
        roles.append({"id": r.id, "name": r.name, "users": users,
                      "modules": {m: _match({c for c in codes if c.startswith(prefix)}, t) for m, (t, prefix) in tpl.items()}})
    return ok({"roles": roles, "templates": {m: ["No access", *t.keys()] for m, (t, _) in tpl.items()},
               "labels": MODULE_LABELS})


class AllocationIn(Input):
    module: str
    template: str = Field(min_length=2, max_length=60)


@router.put("/module-access/{role_id}")
def set_module_access(role_id: str, body: AllocationIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    if not is_admin(user):
        raise HTTPException(403, "Only a company administrator can allocate modules")
    role = db.get(Role, role_id)
    if not role or role.organization_id != user.organization_id:
        raise HTTPException(404, "Role not found")
    tpl, _ = _templates()
    if body.module not in tpl:
        raise HTTPException(422, "Unknown module")
    templates, prefix = tpl[body.module]
    if body.template != "No access" and body.template not in templates:
        raise HTTPException(422, "Unknown access level")
    wanted = set() if body.template == "No access" else set(templates[body.template])
    perms = {p.code: p for p in db.scalars(select(Permission).where(Permission.code.in_(wanted or {""})))}
    for c in wanted - set(perms):
        perms[c] = Permission(code=c)
        db.add(perms[c])
    db.flush()
    current = {p.permission.code: p for p in role.permissions if p.permission.code.startswith(prefix)}
    for c, link in current.items():
        if c not in wanted:
            db.delete(link)
    for c in wanted - set(current):
        db.add(RolePermission(role_id=role.id, permission_id=perms[c].id))
    db.flush()
    audit(db, request, user, "home.module_access_saved", role, old={"codes": sorted(current)}, new={"module": body.module, "level": body.template})
    return ok({"id": role.id}, f"{MODULE_LABELS[body.module]}: {body.template} for {role.name}")


# ------------------------------------------------------------------ Administration → Module Access → Page visibility (2026-11-19)
import re as _re

PATH_RE = _re.compile(r"^/[a-z0-9/_-]{0,118}$")


def hidden_pages(db, user) -> list[str]:
    """Menu pages (tabs) Admin restricted to roles this user does not hold. Admins see everything."""
    from app.models import PageVisibility
    if is_admin(user):
        return []
    mine = {g.role_id for g in user.grants}
    return sorted(r.path for r in db.scalars(select(PageVisibility).where(PageVisibility.organization_id == user.organization_id,
                                                                          PageVisibility.restricted.is_(True)))
                  if not (mine & set(r.role_ids or [])))


@router.get("/page-visibility")
def page_visibility(user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.models import PageVisibility
    if not is_admin(user):
        raise HTTPException(403, "Only a company administrator can control page visibility")
    rules = {r.path: {"restricted": r.restricted, "role_ids": r.role_ids or []}
             for r in db.scalars(select(PageVisibility).where(PageVisibility.organization_id == user.organization_id))}
    roles = [{"id": r.id, "name": r.name} for r in db.scalars(select(Role).where(Role.organization_id == user.organization_id).order_by(Role.name))]
    return ok({"rules": rules, "roles": roles})


class VisibilityIn(Input):
    path: str = Field(min_length=1, max_length=120)
    restricted: bool
    role_ids: list[str] = Field(default_factory=list, max_length=200)


@router.put("/page-visibility")
def set_page_visibility(body: VisibilityIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.models import PageVisibility
    from app.db.base import utcnow
    if not is_admin(user):
        raise HTTPException(403, "Only a company administrator can control page visibility")
    if not PATH_RE.match(body.path):
        raise HTTPException(422, "Unknown page")
    valid = set(db.scalars(select(Role.id).where(Role.organization_id == user.organization_id)))
    if set(body.role_ids) - valid:
        raise HTTPException(422, "Unknown role")
    row = db.get(PageVisibility, (user.organization_id, body.path))
    old = {"restricted": row.restricted, "role_ids": row.role_ids} if row else None
    if not row:
        row = PageVisibility(organization_id=user.organization_id, path=body.path)
        db.add(row)
    row.restricted, row.role_ids, row.updated_by, row.updated_at = body.restricted, sorted(set(body.role_ids)), user.id, utcnow()
    db.flush()
    names = {r.id: r.name for r in db.scalars(select(Role).where(Role.id.in_(body.role_ids or [""])))}
    audit(db, request, user, "home.page_visibility_saved", db.get(__import__("app.models", fromlist=["Organization"]).Organization, user.organization_id),
          old=old, new={"page": body.path, "restricted": body.restricted, "roles": sorted(names.values())})
    return ok({"path": body.path, "restricted": row.restricted, "role_ids": row.role_ids},
              f"{body.path}: " + ("visible only to " + (", ".join(sorted(names.values())) or "Admin") if body.restricted else "visible to everyone with access"))



def is_planner(db, user) -> bool:
    """Project Manager of a project, or given CAPEX / S-Curve planning access by Admin (Project Monitoring)."""
    from app.models import PmPlanningAccess
    if user.employee_id and db.scalar(select(Project.id).where(Project.organization_id == user.organization_id,
                                                               Project.manager_id == user.employee_id, Project.is_active.is_(True)).limit(1)):
        return True
    return db.scalar(select(PmPlanningAccess.id).where(PmPlanningAccess.user_id == user.id, PmPlanningAccess.is_active.is_(True)).limit(1)) is not None
