"""Project-Manager KPAs and the consolidated Target Management view (2026-11-21).

GET  /performance/project-kpas?cycle_id=…            project → Project Manager → KPA → target rows (+ exceptions)
POST /performance/project-kpas/reassign             apply a pending reassignment / end (controlled process)
GET  /performance/project-kpas/history               every project → manager link, current and ended
GET  /performance/project-kpas/projects              project list for the KPA Library scope picker
POST /performance/project-kpas/targets               create a project KPA target (Draft)
PUT  /performance/project-kpas/targets/{id}          change it (Draft until re-approved)
POST /performance/project-kpas/targets/{id}/approve  approve → applied to the Project Manager's KPA line
POST /performance/project-kpas/targets/{id}/deactivate
GET  /performance/project-kpas/targets/{id}/history
GET  /performance/project-kpas/consolidated?cycle_id=…  every KPA: role, department and project based
GET  /performance/project-kpas/alerts                exceptions and upload conflicts (notifications)"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import or_, select

from app.api.v1.auth import ok
from app.api.v1.kpa_targets import can_edit, can_view
from app.core.permissions import current_user
from app.db.session import get_db
from app.models import (
    AppraisalCycle, BusinessRole, Employee, EmployeeBusinessRole, KpaDefinition, KpaFyTarget, MeasurementUnit, OrganizationNode,
    Project, RoleKpaMapping,
)
from app.models.monitoring import PmProject
from app.models.project_kpa import ProjectKpaTarget, ProjectKpaTargetHistory, UploadBatch
from app.models.role_targets import ALL_DEPARTMENTS, RoleKpaTarget
from app.schemas.foundation import Input
from app.services import project_kpa as S
from app.services import role_targets as rt
from app.services import performance as perf

router = APIRouter(prefix="/performance/project-kpas", tags=["Project-Manager KPAs"])


def viewer(user=Depends(current_user)):
    if not can_view(user):
        raise HTTPException(403, "Target Management is available to administrators and target managers")
    return user


def cycle_of(db, user, cycle_id) -> AppraisalCycle:
    c = db.get(AppraisalCycle, cycle_id)
    if not c or c.organization_id != user.organization_id:
        raise HTTPException(404, "Financial year not found")
    return c


def rights(db, user) -> dict:
    a = rt.Access(db, user)
    return {"can_manage": a.manage, "can_approve": a.approve, "can_reassign": a.manage or a.approve}


@router.get("")
def project_kpas(request: Request, cycle_id: str | None = None, user=Depends(viewer), db=Depends(get_db, scope="function")):
    perf.lock(db, user)
    synced = S.sync(db, request, user)
    cycle = cycle_of(db, user, cycle_id) if cycle_id else None
    rows = S.project_rows(db, user.organization_id, cycle)
    return ok({"rows": rows, "sync": synced, **rights(db, user),
               "cycle": {"id": cycle.id, "name": cycle.name, "start": cycle.start_date.isoformat(), "end": cycle.end_date.isoformat()} if cycle else None})


class ReassignIn(Input):
    project_id: str
    kpa_id: str | None = None
    effective_date: date
    reason: str = Field(min_length=3, max_length=2000)


@router.post("/reassign")
def reassign(body: ReassignIn, request: Request, user=Depends(viewer), db=Depends(get_db, scope="function")):
    a = rt.Access(db, user)
    if not (a.manage or a.approve):
        raise HTTPException(403, "Your role cannot reassign project KPAs")
    p = db.get(Project, body.project_id)
    if not p or p.organization_id != user.organization_id:
        raise HTTPException(404, "Project not found")
    result = S.reassign(db, request, user, body.project_id, body.kpa_id, body.effective_date, body.reason)
    return ok(result, f"{p.name}: {result['reassigned']} KPA(s) moved to the current Project Manager, {result['ended']} ended, "
                      f"from {body.effective_date.isoformat()}. Earlier targets and actuals stay with the previous manager.")


@router.get("/history")
def history(project_id: str | None = None, user=Depends(viewer), db=Depends(get_db, scope="function")):
    return ok(S.link_history(db, user.organization_id, project_id))


@router.get("/projects")
def projects(user=Depends(current_user), db=Depends(get_db, scope="function")):
    if not (perf.is_admin(user) or can_view(user)):
        raise HTTPException(403, "Not allowed")
    names = {e.id: e.full_name or e.employee_number for e in db.scalars(select(Employee).where(Employee.organization_id == user.organization_id))}
    out = []
    for p, m in db.execute(select(Project, PmProject).outerjoin(PmProject, PmProject.project_id == Project.id).where(
            Project.organization_id == user.organization_id, Project.is_active.is_(True)).order_by(Project.name)):
        if m is not None and m.dropped:
            continue
        out.append({"id": p.id, "code": S.project_label(p, m), "name": p.name, "manager": names.get(p.manager_id),
                    "ongoing": S.is_ongoing(p, m)})
    return ok(out)


@router.get("/match")
def match(user=Depends(viewer), db=Depends(get_db, scope="function")):
    """KPAs named after a project, e.g. "% of DPMS updates on monthly basis (Caster-IV)", with the proposed project."""
    return ok({"items": S.match_proposals(db, user.organization_id), **rights(db, user)})


class MatchItem(Input):
    kpa_id: str
    project_id: str


class MatchIn(Input):
    items: list[MatchItem] = Field(min_length=1, max_length=2000)


@router.post("/match")
def apply_match(body: MatchIn, request: Request, user=Depends(viewer), db=Depends(get_db, scope="function")):
    a = rt.Access(db, user)
    if not a.manage:
        raise HTTPException(403, "Your role cannot change project KPAs")
    r = S.apply_matches(db, request, user, [i.model_dump() for i in body.items])
    return ok(r, f"{r['matched']} KPA(s) linked to their project; {r['created']} given to the Project Manager now"
                 + (f"; {r['missing_pm']} project/KPA pair(s) wait for a Project Manager in Project Monitoring" if r["missing_pm"] else ""))


class TargetIn(Input):
    cycle_id: str
    project_id: str
    kpa_id: str
    target_type: Literal["Number", "Percentage", "Amount", "Text", "Milestone", "Formula"] = "Number"
    target_value: str = Field(min_length=1, max_length=200)
    unit: str = Field(default="", max_length=60)
    frequency: Literal["Monthly", "Quarterly", "Half-Yearly", "Annual"] = "Monthly"
    weightage: str = Field(max_length=10)
    measurement_method: str = Field(default="", max_length=2000)
    effective_from: date | None = None
    effective_to: date | None = None
    remarks: str = Field(default="", max_length=2000)
    reason: str = Field(default="", max_length=2000)
    version: int | None = None


def _target(db, user, key) -> ProjectKpaTarget:
    t = db.get(ProjectKpaTarget, key)
    if not t or t.organization_id != user.organization_id:
        raise HTTPException(404, "Target not found")
    return t


@router.post("/targets", status_code=201)
def create_target(body: TargetIn, request: Request, user=Depends(viewer), db=Depends(get_db, scope="function")):
    t = S.save_target(db, request, rt.Access(db, user), body)
    return ok({"id": t.id, "version": t.version, "status": t.status}, "Target saved as draft: approve it to apply it to the Project Manager")


@router.put("/targets/{key}")
def update_target(key: str, body: TargetIn, request: Request, user=Depends(viewer), db=Depends(get_db, scope="function")):
    t = _target(db, user, key)
    if body.version is None:
        raise HTTPException(422, "Reload the target before changing it")
    if (body.cycle_id, body.project_id, body.kpa_id) != (t.cycle_id, t.project_id, t.kpa_id):
        raise HTTPException(422, "The year, project and KPA of a target cannot change")
    t = S.save_target(db, request, rt.Access(db, user), body, existing=t)
    msg = "Change saved as draft" + (": the approved target stays in force until this is approved" if t.revision_no else "")
    return ok({"id": t.id, "version": t.version, "status": t.status}, msg)


class DecisionIn(Input):
    remarks: str = Field(default="", max_length=2000)
    version: int | None = None


@router.post("/targets/{key}/approve")
def approve_target(key: str, body: DecisionIn, request: Request, user=Depends(viewer), db=Depends(get_db, scope="function")):
    perf.lock(db, user)
    t = _target(db, user, key)
    if body.version is not None and body.version != t.version:
        raise HTTPException(409, "This target was changed by someone else. Reload and try again")
    n = S.approve_target(db, request, rt.Access(db, user), t, body.remarks)
    return ok({"id": t.id, "version": t.version, "status": t.status, "applied": n},
              f"Target approved and applied to {n} Project Manager KPA line(s)" if n else "Target approved (no Project Manager line yet)")


@router.post("/targets/{key}/deactivate")
def deactivate_target(key: str, body: DecisionIn, request: Request, user=Depends(viewer), db=Depends(get_db, scope="function")):
    t = _target(db, user, key)
    S.deactivate_target(db, request, rt.Access(db, user), t, body.remarks)
    return ok({"id": t.id, "version": t.version, "status": t.status}, "Target deactivated (targets already written stay in the history)")


@router.get("/targets/{key}/history")
def target_history(key: str, user=Depends(viewer), db=Depends(get_db, scope="function")):
    t = _target(db, user, key)
    rows = db.scalars(select(ProjectKpaTargetHistory).where(ProjectKpaTargetHistory.target_id == t.id).order_by(ProjectKpaTargetHistory.created_at))
    return ok([{"action": h.action, "old": h.old, "new": h.new, "reason": h.reason, "by": h.actor_name,
                "at": h.created_at.isoformat() if h.created_at else None} for h in rows])


# ------------------------------------------------------------------ consolidated view
@router.get("/consolidated")
def consolidated(request: Request, cycle_id: str, user=Depends(viewer), db=Depends(get_db, scope="function")):
    """Every KPA in one list for the year: role-based and department-based lines of the Role–KPA–Target
    Master, role mappings without a master line, Project-Manager (project-based) lines and unassigned KPAs."""
    org = user.organization_id
    cycle = cycle_of(db, user, cycle_id)
    perf.lock(db, user)
    S.sync(db, request, user, notify_admins=False)
    kpas = {k.id: k for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == org, KpaDefinition.is_active.is_(True)))}
    units = {u.id: u.name for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id == org))}
    depts = {d.id: d.name for d in db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == org))}
    roles = {r.id: r for r in rt.roles(db, org)}
    sheet = {t.kpa_id: t for t in db.scalars(select(KpaFyTarget).where(KpaFyTarget.cycle_id == cycle.id))}
    employees = {e.id: e for e in db.scalars(select(Employee).where(Employee.organization_id == org, Employee.deleted_at.is_(None)))}
    # Current holders of each role (role assignments only; Project Manager lines are listed per project).
    holders: dict[str, set] = {}
    for a in db.scalars(select(EmployeeBusinessRole).where(
            EmployeeBusinessRole.organization_id == org, or_(EmployeeBusinessRole.source.is_(None), EmployeeBusinessRole.source != "pm"),
            EmployeeBusinessRole.effective_from <= cycle.end_date,
            or_(EmployeeBusinessRole.effective_to.is_(None), EmployeeBusinessRole.effective_to >= cycle.start_date))):
        if a.employee_id in employees and employees[a.employee_id].status in ("Active", "Transferred"):
            holders.setdefault(a.role_id, set()).add(a.employee_id)

    def people(ids):
        return sorted(({"id": i, "name": employees[i].full_name or employees[i].employee_number, "number": employees[i].employee_number,
                        "department_id": employees[i].department_id} for i in ids if i in employees), key=lambda x: x["name"])

    def sheet_annual(kid):
        t = sheet.get(kid)
        return float(t.annual) if t and t.annual is not None else None

    rows = []
    covered = set()
    pm_kpa = {k.id for k in kpas.values() if k.project_wise and k.assign_to_pm}
    for line in db.scalars(select(RoleKpaTarget).where(RoleKpaTarget.organization_id == org, RoleKpaTarget.cycle_id == cycle.id)):
        k = kpas.get(line.kpa_id)
        role = roles.get(line.role_id) or db.get(BusinessRole, line.role_id)
        covered.add((line.role_id, line.kpa_id))
        ids = holders.get(line.role_id, set())
        if line.department_key != ALL_DEPARTMENTS:
            ids = {i for i in ids if employees[i].department_id == line.department_key}
        rows.append({"type": "Department" if line.department_key != ALL_DEPARTMENTS else "Role", "source": "Role–KPA–Target Master",
                     "kpa_id": line.kpa_id, "kpa_code": line.kpa_code, "kpa_name": line.kpa_name, "uom": units.get(k.unit_id, "") if k else line.unit,
                     "role_id": line.role_id, "role_name": role.name if role else "", "department_id": None if line.department_key == ALL_DEPARTMENTS else line.department_key,
                     "department_name": "All departments" if line.department_key == ALL_DEPARTMENTS else depts.get(line.department_key, ""),
                     "project_id": None, "project_code": "", "project_name": "", "employees": people(ids),
                     "target_value": line.target_value, "unit": line.unit, "frequency": line.frequency, "weightage": rt.fmt_weight(line.weightage),
                     "period": f"{line.effective_from.isoformat()} – {line.effective_to.isoformat() if line.effective_to else cycle.end_date.isoformat()}",
                     "status": line.status, "sheet_annual": sheet_annual(line.kpa_id), "note": "", "ref": line.id})
    mapped = set()
    for m in db.scalars(select(RoleKpaMapping).where(RoleKpaMapping.organization_id == org, RoleKpaMapping.is_active.is_(True))):
        k = kpas.get(m.kpa_id)
        if not k or m.role_id not in roles:
            continue
        mapped.add(m.kpa_id)
        if m.kpa_id in pm_kpa or (m.role_id, m.kpa_id) in covered:
            continue
        rows.append({"type": "Role", "source": "Role mapping (KPA Library)", "kpa_id": k.id, "kpa_code": k.code, "kpa_name": k.name,
                     "uom": units.get(k.unit_id, ""), "role_id": m.role_id, "role_name": roles[m.role_id].name, "department_id": None,
                     "department_name": "All departments", "project_id": None, "project_code": "", "project_name": "",
                     "employees": people(holders.get(m.role_id, set())), "target_value": None, "unit": units.get(k.unit_id, ""),
                     "frequency": k.reporting_frequency, "weightage": None, "period": "", "status": "No role target",
                     "sheet_annual": sheet_annual(k.id), "note": "Project-wise: one line per assigned project" if k.project_wise else "", "ref": None})
    for r in S.project_rows(db, org, cycle):
        t = r["target"] or {}
        approved = t.get("approved") or {}
        person = r["assigned"] or r["manager"]
        rows.append({"type": "Project", "source": "Project Monitoring (Project Manager)", "kpa_id": r["kpa_id"], "kpa_code": r["kpa_code"],
                     "kpa_name": r["kpa_name"], "uom": r["uom"], "role_id": r["role_id"], "role_name": r["role_name"] or "",
                     "department_id": (person or {}).get("department_id") or r["project_department_id"],
                     "department_name": depts.get((person or {}).get("department_id") or r["project_department_id"] or "", ""),
                     "project_id": r["project_id"], "project_code": r["project_code"], "project_name": r["project_name"],
                     "employees": [person] if person else [], "target_value": approved.get("target_value") or t.get("target_value"),
                     "unit": t.get("unit") or r["uom"], "frequency": t.get("frequency"), "weightage": approved.get("weightage") or t.get("weightage"),
                     "period": (f"{t['effective_from']} – {t.get('effective_to') or cycle.end_date.isoformat()}" if t else ""),
                     "status": (t.get("status") if t else "No project target") if r["assignment_status"] == "Assigned" else r["assignment_status"],
                     "sheet_annual": sheet_annual(r["kpa_id"]), "note": r["note"], "ref": t.get("id")})
        mapped.add(r["kpa_id"])
    for k in kpas.values():
        if k.id in mapped or k.id in pm_kpa:
            continue
        rows.append({"type": "Unassigned", "source": "KPA Library", "kpa_id": k.id, "kpa_code": k.code, "kpa_name": k.name,
                     "uom": units.get(k.unit_id, ""), "role_id": None, "role_name": "", "department_id": None, "department_name": "",
                     "project_id": None, "project_code": "", "project_name": "", "employees": [], "target_value": None,
                     "unit": units.get(k.unit_id, ""), "frequency": k.reporting_frequency, "weightage": None, "period": "",
                     "status": "No role", "sheet_annual": sheet_annual(k.id), "note": "Give the KPA a role in the KPA Library", "ref": None})
    rows.sort(key=lambda r: (r["kpa_code"], r["type"], r["role_name"], r["project_name"]))
    return ok({"cycle": {"id": cycle.id, "name": cycle.name}, "rows": rows,
               "departments": sorted(({"id": i, "name": n} for i, n in depts.items() if any(r["department_id"] == i for r in rows)), key=lambda d: d["name"]),
               "can_edit": can_edit(user), **rights(db, user)})


@router.get("/alerts")
def alerts(user=Depends(viewer), db=Depends(get_db, scope="function")):
    org = user.organization_id
    s = S.state(db, org)
    names = {e.id: e.full_name or e.employee_number for e in db.scalars(select(Employee).where(Employee.organization_id == org))}

    def proj(i):
        p, m = i.get("project"), i.get("pm")
        return {"id": p.id, "code": S.project_label(p, m), "name": p.name} if p else None

    since = date.today() - timedelta(days=30)
    uploads = [b for b in db.scalars(select(UploadBatch).where(UploadBatch.organization_id == org, UploadBatch.status == "Previewed")
                                     .order_by(UploadBatch.created_at.desc()).limit(50))
               if b.created_at and b.created_at.date() >= since and ((b.counts or {}).get("status_Error") or (b.counts or {}).get("status_Conflict"))]
    drafts = db.scalars(select(ProjectKpaTarget).where(ProjectKpaTarget.organization_id == org, ProjectKpaTarget.status == "Draft")).all()
    return ok({
        "missing_pm": sorted({x["id"]: x for x in (proj(i) for i in s["missing_pm"]) if x}.values(), key=lambda x: x["name"]),
        "reassign": [{"project": proj(i), "kpa": f"{i['kpa'].code} · {i['kpa'].name}", "from": names.get(i["link"].employee_id),
                      "to": (i["manager"].full_name or i["manager"].employee_number) if i["manager"] else None} for i in s["reassign"]],
        "out_of_scope": [{"project": proj(i), "kpa": f"{i['kpa'].code} · {i['kpa'].name}" if i["kpa"] else "", "why": i.get("why")} for i in s["end"]],
        "no_role": [f"{i['kpa'].code} · {i['kpa'].name}" for i in s["no_role"]],
        "draft_targets": len(drafts),
        "uploads": [{"id": b.id, "module": svc_name(b.module), "file": b.file_name, "by": b.created_by_name,
                     "errors": (b.counts or {}).get("status_Error", 0), "conflicts": (b.counts or {}).get("status_Conflict", 0),
                     "at": b.created_at.isoformat()} for b in uploads],
    })


def svc_name(module):
    from app.services.upload_reconcile import MODULES
    return MODULES.get(module, module)
