"""People views built on the published Organisation Structure (2026-11-17).

* Employee profile (organisation chart card click / employee list): identity, reporting officer,
  direct reports, assigned projects, KPAs and a current performance summary.
* My reporting hierarchy (home page after sign-in): path up to the Department Head, own position,
  direct reports.
* Team projects for managers (home page), within hierarchy permissions.
* Reporting change log, alternate Structure Approvers and the role / authority change log.
* Project Assignment overview (every employee with current projects) and assignment history.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from pydantic import Field
from sqlalchemy import select, or_, func

from app.api.v1.auth import ok
from app.core.permissions import current_user, scopes, employee_filter
from app.db.session import get_db
from app.models import (
    AppraisalCycle, AppraisalPeriod, AuthorityChange, Employee, EmployeeKpaPlan, MonthlyPerformance,
    OrganizationNode, Project, ProjectAssignment, ProjectAssignmentHistory, ProjectRole, ReportingChangeLog,
    ReportingRelationship, StructureApprover, User, HierarchyPerson, HierarchyResponsibility,
)
from app.schemas.foundation import Input
from app.services import performance as perf
from app.services.audit import record

router = APIRouter(prefix="/performance", tags=["People & hierarchy"])


# ------------------------------------------------------------------ helpers
def _names(db, org):
    return {n.id: n.name for n in db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == org))}


def _person(e, names=None):
    if not e:
        return None
    names = names or {}
    return {"id": e.id, "name": e.full_name or e.employee_number, "employee_number": e.employee_number,
            "designation": names.get(e.designation_id, ""), "department": names.get(e.department_id, ""),
            "department_id": e.department_id}


def chart_edges(db, user):
    """employee_id -> (reporting officer 1, reporting officer 2) in the chart in effect."""
    from app.services.reporting import published_context
    version, day = published_context(db, user)
    result: dict[str, tuple[str | None, str | None]] = {}
    if not version:
        for e in db.scalars(select(Employee).where(Employee.organization_id == user.organization_id, Employee.deleted_at.is_(None))):
            if e.reporting_officer_id:
                result[e.id] = (e.reporting_officer_id, None)
        return None, result
    for r in db.scalars(select(ReportingRelationship).where(
            ReportingRelationship.structure_id == version.id, ReportingRelationship.relationship_type == "REPORTING_OFFICER",
            ReportingRelationship.effective_from <= day,
            or_(ReportingRelationship.effective_to.is_(None), ReportingRelationship.effective_to >= day))):
        primary, secondary = result.get(r.employee_id, (None, None))
        result[r.employee_id] = (r.manager_id, secondary) if r.is_primary else (primary, r.manager_id)
    for p in db.scalars(select(HierarchyPerson).where(HierarchyPerson.structure_id == version.id)):
        result.setdefault(p.employee_id, (None, None))
    return version, result


def subordinates(edges, employee_id):
    """Everyone below an employee (reporting officer 1 or 2), any depth."""
    below, frontier = set(), {employee_id}
    while frontier:
        frontier = {e for e, (m, s) in edges.items() if (m in frontier or s in frontier) and e not in below and e != employee_id}
        below |= frontier
    return below


def can_view_employee(db, user, employee_id):
    if perf.is_admin(user) or user.is_super_admin or employee_id == user.employee_id:
        return True
    return bool(db.scalar(select(Employee.id).where(Employee.id == employee_id, employee_filter(db, user, "employee.view"))))


def current_cycle(db, user):
    day = perf.today(db, user)
    cycles = list(db.scalars(select(AppraisalCycle).where(AppraisalCycle.organization_id == user.organization_id)
                             .order_by(AppraisalCycle.start_date.desc())))
    return next((c for c in cycles if c.start_date <= day <= c.end_date), cycles[0] if cycles else None)


def _number(value):
    try:
        return Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, AttributeError, ValueError):
        return None


def active_projects(db, user, employee_ids):
    day = perf.today(db, user)
    rows = db.execute(select(ProjectAssignment, Project).join(Project, Project.id == ProjectAssignment.project_id).where(
        ProjectAssignment.organization_id == user.organization_id, ProjectAssignment.employee_id.in_(list(employee_ids) or [""]),
        ProjectAssignment.status == "Active", ProjectAssignment.effective_from <= day,
        or_(ProjectAssignment.effective_to.is_(None), ProjectAssignment.effective_to >= day))).all()
    roles = {r.id: r.name for r in db.scalars(select(ProjectRole).where(ProjectRole.organization_id == user.organization_id))}
    return [{"assignment_id": a.id, "employee_id": a.employee_id, "project_id": p.id, "code": p.code, "name": p.name,
             "role": roles.get(a.role_id, ""), "effective_from": a.effective_from.isoformat(),
             "effective_to": a.effective_to.isoformat() if a.effective_to else None,
             "lifecycle": p.lifecycle_status, "start": p.start_date.isoformat() if p.start_date else None,
             "finish": p.planned_completion_date.isoformat() if p.planned_completion_date else None,
             "manager_id": p.manager_id} for a, p in rows]


# ------------------------------------------------------------------ employee profile
@router.get("/people/profile/{employee_id}")
def profile(employee_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    employee = db.get(Employee, employee_id)
    if not employee or employee.organization_id != user.organization_id or employee.deleted_at or not can_view_employee(db, user, employee_id):
        raise HTTPException(404, "Employee not found")
    names = _names(db, user.organization_id)
    version, edges = chart_edges(db, user)
    manager, secondary = edges.get(employee_id, (None, None))
    reports = sorted((_person(db.get(Employee, e), names) for e, (m, s) in edges.items() if m == employee_id or s == employee_id),
                     key=lambda p: p["name"].casefold())
    responsibilities = []
    if version:
        person = db.scalar(select(HierarchyPerson).where(HierarchyPerson.structure_id == version.id, HierarchyPerson.employee_id == employee_id))
        if person:
            responsibilities = [r.text for r in db.scalars(select(HierarchyResponsibility).where(
                HierarchyResponsibility.person_id == person.id).order_by(HierarchyResponsibility.display_order))]
    from app.services.workflow import visible_employee_ids
    performance_visible = employee_id in visible_employee_ids(db, user)
    kpas, summary, cycle = [], None, current_cycle(db, user)
    if performance_visible:
        day = perf.today(db, user)
        start, end = (cycle.start_date, cycle.end_date) if cycle else (day, day)
        plans = list(db.scalars(select(EmployeeKpaPlan).where(
            EmployeeKpaPlan.organization_id == user.organization_id, EmployeeKpaPlan.employee_id == employee_id,
            EmployeeKpaPlan.effective_from <= end, or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= start))
            .order_by(EmployeeKpaPlan.kpa_code)))
        kpas = [{"id": p.id, "code": p.kpa_code, "name": p.kpa_name, "unit": p.unit_name, "weightage": p.weightage} for p in plans]
        monthly = []
        if cycle:
            monthly = list(db.scalars(select(MonthlyPerformance).join(AppraisalPeriod, AppraisalPeriod.id == MonthlyPerformance.period_id).where(
                MonthlyPerformance.employee_id == employee_id, AppraisalPeriod.cycle_id == cycle.id)))
        ratios = []
        for m in monthly:
            t, a = _number(m.target), _number(m.actual)
            if t and a is not None and t > 0:
                ratios.append(float(a / t * 100))
        summary = {"cycle": cycle.name if cycle else None, "kpas": len(plans),
                   "updated": sum(1 for m in monthly if m.actual not in (None, "")),
                   "approved": sum(1 for m in monthly if m.workflow_status in ("Approved", "Locked")),
                   "pending_review": sum(1 for m in monthly if m.workflow_status in ("Submitted", "Resubmitted", "Under Review")),
                   "returned": sum(1 for m in monthly if m.workflow_status == "Returned"),
                   "average_achievement": round(sum(ratios) / len(ratios), 1) if ratios else None}
    return ok({"employee": {**_person(employee, names), "status": employee.status},
               "reporting_officer": _person(db.get(Employee, manager), names) if manager else None,
               "reporting_officer_2": _person(db.get(Employee, secondary), names) if secondary else None,
               "direct_reports": reports, "responsibilities": responsibilities,
               "projects": active_projects(db, user, [employee_id]),
               "kpas": kpas, "performance": summary, "performance_visible": performance_visible,
               "chart": {"number": version.number, "effective_from": str(version.effective_from)} if version else None})


# ------------------------------------------------------------------ my reporting hierarchy (home)
@router.get("/people/my-hierarchy")
def my_hierarchy(user=Depends(current_user), db=Depends(get_db, scope="function")):
    """The signed-in employee's place in the chart in effect: path up to the Department Head
    (top of the chain if no head is found), own card, reporting officers and direct reports."""
    if not user.employee_id:
        return ok({"employee": None, "path": [], "direct_reports": [], "chart": None})
    names = _names(db, user.organization_id)
    version, edges = chart_edges(db, user)
    me = db.get(Employee, user.employee_id)
    in_chart = user.employee_id in edges
    path, seen, current = [], {user.employee_id}, edges.get(user.employee_id, (None, None))[0]
    head_reached = False
    while current and current not in seen and len(path) < 30:
        seen.add(current)
        boss = db.get(Employee, current)
        if not boss:
            break
        card = _person(boss, names)
        upper = edges.get(current, (None, None))[0]
        upper_employee = db.get(Employee, upper) if upper else None
        # The Department Head: top person of my department (the next officer is outside it).
        card["department_head"] = bool(me.department_id and boss.department_id == me.department_id
                                       and (not upper_employee or upper_employee.department_id != me.department_id))
        path.append(card)
        if card["department_head"]:
            head_reached = True
            break
        current = upper
    path.reverse()
    manager, secondary = edges.get(user.employee_id, (None, None))
    reports = sorted((_person(db.get(Employee, e), names) for e, (m, s) in edges.items() if m == user.employee_id or s == user.employee_id),
                     key=lambda p: p["name"].casefold())
    for r in reports:
        r["reports"] = sum(1 for _, (m, s) in edges.items() if m == r["id"])
    return ok({"employee": {**_person(me, names), "in_chart": in_chart},
               "reporting_officer": _person(db.get(Employee, manager), names) if manager else None,
               "reporting_officer_2": _person(db.get(Employee, secondary), names) if secondary else None,
               "path": path, "head_reached": head_reached, "direct_reports": reports,
               "team_size": len(subordinates(edges, user.employee_id)),
               "chart": {"number": version.number, "effective_from": str(version.effective_from)} if version else None})


@router.get("/people/team-projects")
def team_projects(user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Projects of the signed-in manager's reporting team (everyone below them in the chart),
    consolidated by project. Company administrators see every employee's projects."""
    names = _names(db, user.organization_id)
    _, edges = chart_edges(db, user)
    if perf.is_admin(user):
        team = set(db.scalars(select(Employee.id).where(Employee.organization_id == user.organization_id, Employee.deleted_at.is_(None))))
        scope = "organisation"
    elif user.employee_id:
        team = subordinates(edges, user.employee_id)
        access = scopes(user, "employee.view")
        me = db.get(Employee, user.employee_id)
        if "department" in access and me and me.department_id:
            team |= set(db.scalars(select(Employee.id).where(Employee.organization_id == user.organization_id,
                                                             Employee.department_id == me.department_id, Employee.deleted_at.is_(None))))
        team.discard(user.employee_id)
        scope = "team"
    else:
        team, scope = set(), "team"
    rows = active_projects(db, user, team) if team else []
    projects: dict[str, dict] = {}
    for r in rows:
        p = projects.setdefault(r["project_id"], {k: r[k] for k in ("project_id", "code", "name", "lifecycle", "start", "finish")} | {"members": []})
        e = db.get(Employee, r["employee_id"])
        p["members"].append({**_person(e, names), "role": r["role"]})
    result = sorted(projects.values(), key=lambda p: p["name"].casefold())
    return ok({"scope": scope, "team_size": len(team), "projects": result})


# ------------------------------------------------------------------ logs
def _who_user(db, user_id):
    u = db.get(User, user_id) if user_id else None
    return u.full_name if u else ("System" if not user_id else "")


@router.get("/people/reporting-changes")
def reporting_changes(employee_id: str | None = None, limit: int = Query(200, ge=1, le=2000),
                      user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services.structure import can_approve
    if not (perf.is_admin(user) or can_approve(user) or (employee_id and employee_id == user.employee_id)):
        raise HTTPException(403, "Only administrators and structure approvers can see the reporting change log")
    query = select(ReportingChangeLog).where(ReportingChangeLog.organization_id == user.organization_id)
    if employee_id:
        query = query.where(ReportingChangeLog.employee_id == employee_id)
    names = _names(db, user.organization_id)
    out = []
    for r in db.scalars(query.order_by(ReportingChangeLog.changed_at.desc()).limit(limit)):
        e = lambda i: _person(db.get(Employee, i), names) if i else None
        out.append({"id": r.id, "employee": e(r.employee_id), "old_manager": e(r.old_manager_id), "new_manager": e(r.new_manager_id),
                    "old_secondary": e(r.old_secondary_id), "new_secondary": e(r.new_secondary_id),
                    "area_of_responsibility": r.area_of_responsibility,
                    "effective_date": r.effective_date.isoformat() if r.effective_date else None, "reason": r.reason,
                    "source": r.source, "changed_by": _who_user(db, r.changed_by), "changed_at": r.changed_at.isoformat()})
    return ok(out)


def _admin(user):
    if not (user.is_super_admin or "organization" in scopes(user, "admin.users")):
        raise HTTPException(403, "Only a Company Admin or Super Admin can do this")


@router.get("/people/authority-changes")
def authority_changes(limit: int = Query(300, ge=1, le=3000), user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    out = []
    for r in db.scalars(select(AuthorityChange).where(AuthorityChange.organization_id == user.organization_id)
                        .order_by(AuthorityChange.changed_at.desc()).limit(limit)):
        subject = db.get(User, r.subject_user_id) if r.subject_user_id else None
        emp = db.get(Employee, r.subject_employee_id) if r.subject_employee_id else None
        out.append({"id": r.id, "kind": r.kind, "subject": (emp.full_name if emp else None) or (subject.full_name if subject else ""),
                    "employee_number": emp.employee_number if emp else None, "old_value": r.old_value, "new_value": r.new_value,
                    "reason": r.reason, "changed_by": _who_user(db, r.changed_by), "changed_at": r.changed_at.isoformat()})
    return ok(out)


def log_authority(db, user, kind, subject_user=None, employee_id=None, old=None, new=None, reason=None):
    db.add(AuthorityChange(organization_id=user.organization_id, subject_user_id=subject_user.id if subject_user else None,
                           subject_employee_id=employee_id or (subject_user.employee_id if subject_user else None),
                           kind=kind, old_value=old, new_value=new, reason=reason, changed_by=user.id))


# ------------------------------------------------------------------ structure approvers
@router.get("/people/structure-approvers")
def structure_approvers(user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services.structure import can_approve
    if not (perf.is_admin(user) or can_approve(user) or "organization" in scopes(user, "admin.users")):
        raise HTTPException(403, "Not allowed")
    names = _names(db, user.organization_id)
    rows = []
    for a in db.scalars(select(StructureApprover).where(StructureApprover.organization_id == user.organization_id,
                                                        StructureApprover.is_active.is_(True)).order_by(StructureApprover.created_at)):
        rows.append({"id": a.id, "employee": _person(db.get(Employee, a.employee_id), names), "reason": a.reason,
                     "assigned_by": _who_user(db, a.created_by), "assigned_at": a.created_at.isoformat() if a.created_at else None})
    # Department Heads hold the authority by default.
    heads = []
    from app.services.reporting import published_context
    version, _ = published_context(db, user)
    if version:
        from app.services.reporting import headed_department

        class _U:  # a light stand-in for headed_department(), which needs .employee_id/.organization_id
            def __init__(self, emp):
                self.employee_id, self.organization_id = emp, user.organization_id
        for p in db.scalars(select(HierarchyPerson).where(HierarchyPerson.structure_id == version.id)):
            if headed_department(db, _U(p.employee_id))[1] is not None:
                heads.append(_person(db.get(Employee, p.employee_id), names))
    return ok({"alternates": rows, "department_heads": sorted([h for h in heads if h], key=lambda h: h["name"].casefold()),
               "can_manage": user.is_super_admin or "organization" in scopes(user, "admin.users")})


class ApproverIn(Input):
    employee_id: str
    reason: str = Field(min_length=3, max_length=2000)


@router.post("/people/structure-approvers", status_code=201)
def add_structure_approver(body: ApproverIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    e = db.get(Employee, body.employee_id)
    if not e or e.organization_id != user.organization_id or e.deleted_at:
        raise HTTPException(404, "Employee not found")
    if db.scalar(select(StructureApprover.id).where(StructureApprover.organization_id == user.organization_id,
                                                    StructureApprover.employee_id == e.id, StructureApprover.is_active.is_(True))):
        raise HTTPException(409, f"{e.full_name} is already an alternate Structure Approver")
    row = StructureApprover(organization_id=user.organization_id, employee_id=e.id, reason=body.reason, created_by=user.id, updated_by=user.id)
    db.add(row)
    db.flush()
    account = db.scalar(select(User).where(User.employee_id == e.id))
    log_authority(db, user, "structure_approver_assigned", account, e.id, None, "Alternate Structure Approver", body.reason)
    record(db, request, user, "structure.approver_assigned", row, new={"employee": e.employee_number, "reason": body.reason})
    return ok({"id": row.id}, f"{e.full_name} can now approve organisation structure versions")


class RemoveIn(Input):
    reason: str = Field(min_length=3, max_length=2000)


@router.post("/people/structure-approvers/{key}/remove")
def remove_structure_approver(key: str, body: RemoveIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    _admin(user)
    row = db.get(StructureApprover, key)
    if not row or row.organization_id != user.organization_id or not row.is_active:
        raise HTTPException(404, "Approver not found")
    from app.db.base import utcnow
    row.is_active, row.revoked_at, row.revoked_by, row.updated_by = False, utcnow(), user.id, user.id
    e = db.get(Employee, row.employee_id)
    account = db.scalar(select(User).where(User.employee_id == row.employee_id))
    log_authority(db, user, "structure_approver_removed", account, row.employee_id, "Alternate Structure Approver", None, body.reason)
    record(db, request, user, "structure.approver_removed", row, old={"employee": e.employee_number if e else None}, new={"reason": body.reason})
    return ok({"id": row.id}, "Alternate Structure Approver removed")


# ------------------------------------------------------------------ structure editors (2026-11-19)
@router.get("/people/structure-editors")
def structure_editors(user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Employees nominated by Admin to create and edit the Organisation Structure."""
    from app.models import StructureEditor
    from app.services.structure import is_structure_admin
    if not is_structure_admin(user):
        raise HTTPException(403, "Not allowed")
    names = _names(db, user.organization_id)
    rows = [{"id": a.id, "employee": _person(db.get(Employee, a.employee_id), names), "reason": a.reason,
             "assigned_by": _who_user(db, a.created_by), "assigned_at": a.created_at.isoformat() if a.created_at else None}
            for a in db.scalars(select(StructureEditor).where(StructureEditor.organization_id == user.organization_id,
                                                              StructureEditor.is_active.is_(True)).order_by(StructureEditor.created_at))]
    return ok({"editors": rows, "can_manage": user.is_super_admin or "organization" in scopes(user, "admin.users")})


@router.post("/people/structure-editors", status_code=201)
def add_structure_editor(body: ApproverIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.models import StructureEditor
    _admin(user)
    e = db.get(Employee, body.employee_id)
    if not e or e.organization_id != user.organization_id or e.deleted_at:
        raise HTTPException(404, "Employee not found")
    if db.scalar(select(StructureEditor.id).where(StructureEditor.organization_id == user.organization_id,
                                                  StructureEditor.employee_id == e.id, StructureEditor.is_active.is_(True))):
        raise HTTPException(409, f"{e.full_name} is already a Structure Editor")
    row = StructureEditor(organization_id=user.organization_id, employee_id=e.id, reason=body.reason, created_by=user.id, updated_by=user.id)
    db.add(row)
    db.flush()
    account = db.scalar(select(User).where(User.employee_id == e.id))
    log_authority(db, user, "structure_editor_assigned", account, e.id, None, "Structure Editor", body.reason)
    record(db, request, user, "structure.editor_assigned", row, new={"employee": e.employee_number, "reason": body.reason})
    note = "" if account else " (this employee has no login yet)"
    return ok({"id": row.id}, f"{e.full_name} can now create and edit the Organisation Structure{note}")


@router.post("/people/structure-editors/{key}/remove")
def remove_structure_editor(key: str, body: RemoveIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.models import StructureEditor
    _admin(user)
    row = db.get(StructureEditor, key)
    if not row or row.organization_id != user.organization_id or not row.is_active:
        raise HTTPException(404, "Structure Editor not found")
    from app.db.base import utcnow
    row.is_active, row.revoked_at, row.revoked_by, row.updated_by = False, utcnow(), user.id, user.id
    e = db.get(Employee, row.employee_id)
    account = db.scalar(select(User).where(User.employee_id == row.employee_id))
    log_authority(db, user, "structure_editor_removed", account, row.employee_id, "Structure Editor", None, body.reason)
    record(db, request, user, "structure.editor_removed", row, old={"employee": e.employee_number if e else None}, new={"reason": body.reason})
    return ok({"id": row.id}, "Structure Editor removed")


# ------------------------------------------------------------------ project assignment overview
@router.get("/project-assignments/overview")
def assignment_overview(search: str = "", user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Every employee the user may see, with their current projects (Project Assignment screen)."""
    if not perf.is_admin(user):
        raise HTTPException(403, "Administrator access is required")
    names = _names(db, user.organization_id)
    query = select(Employee).where(Employee.organization_id == user.organization_id, Employee.deleted_at.is_(None),
                                   Employee.status.in_(("Active", "Transferred")))
    if search.strip():
        like = f"%{search.strip().lower()}%"
        query = query.where(or_(func.lower(Employee.full_name).like(like), func.lower(Employee.employee_number).like(like)))
    employees = list(db.scalars(query.order_by(Employee.full_name).limit(2000)))
    projects = active_projects(db, user, [e.id for e in employees])
    by_employee: dict[str, list] = {}
    for p in projects:
        by_employee.setdefault(p["employee_id"], []).append(p)
    return ok([{**_person(e, names), "projects": sorted(by_employee.get(e.id, []), key=lambda p: p["name"].casefold())} for e in employees])


@router.get("/project-assignments/history")
def assignment_history(employee_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    if not perf.is_admin(user):
        raise HTTPException(403, "Administrator access is required")
    e = db.get(Employee, employee_id)
    if not e or e.organization_id != user.organization_id:
        raise HTTPException(404, "Employee not found")
    out = []
    for h, a, p in db.execute(select(ProjectAssignmentHistory, ProjectAssignment, Project)
                              .join(ProjectAssignment, ProjectAssignment.id == ProjectAssignmentHistory.assignment_id)
                              .join(Project, Project.id == ProjectAssignment.project_id)
                              .where(ProjectAssignment.employee_id == employee_id)
                              .order_by(ProjectAssignmentHistory.created_at.desc())):
        out.append({"id": h.id, "project": p.name, "code": p.code, "action": h.action, "effective_date": h.effective_date.isoformat(),
                    "reason": h.reason, "changed_by": _who_user(db, h.actor_id), "changed_at": h.created_at.isoformat()})
    return ok(out)
