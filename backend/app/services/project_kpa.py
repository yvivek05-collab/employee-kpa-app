"""Project-Manager KPAs (2026-11-21).

A project-wise KPA ticked "Assign to Project Manager" in the KPA Library keeps its name, definition,
unit, weightage and role classification, but its employee comes from Project Monitoring: the
Project Manager of each project (``projects.manager_id``, matched by project id, never by name).

* Automatic: when a project in the KPA's scope has a Project Manager and no assignment yet, the
  Project Manager gets the KPA line "<KPA> (<Project>)" in My KPA / KPA Update. One line per project,
  so a manager of three projects sees three lines. A line the manager already had for that project
  and KPA (e.g. through the old project-specific role) is reused, never duplicated.
* Controlled: a change of Project Manager, or a project leaving the KPA's scope, never moves the
  line by itself. It is listed as "Reassignment required"; an authorised administrator applies it
  with an effective date. The old link and KPA line end the day before (targets, actuals and
  evidence stay with the old manager); the new manager gets a new line from that date.
* Exceptions: projects without a Project Manager and KPAs without a role are listed (and notified).
* Targets: one target per financial year + project + KPA (``project_kpa_targets``). Approved values
  are written to the current Project Manager's line (weightage, approved annual target and locked
  monthly targets by frequency) and follow the line to a new manager on reassignment."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, or_, select

from app.db.base import utcnow
from app.models import (
    AppraisalCycle, BusinessRole, Employee, EmployeeBusinessRole, EmployeeKpaPlan, KpaDefinition, MeasurementUnit,
    Project, RoleKpaMapping, User,
)
from app.models.monitoring import PmProject
from app.models.project_kpa import KpaPmProject, ProjectKpaLink, ProjectKpaTarget, ProjectKpaTargetHistory
from app.services import performance as perf

ONGOING_STAGE = 5  # monitoring_rules.STAGES index of "Ongoing"
SOURCE = "pm"


# ------------------------------------------------------------------ lookups
def pm_kpas(db, org) -> list[KpaDefinition]:
    return list(db.scalars(select(KpaDefinition).where(
        KpaDefinition.organization_id == org, KpaDefinition.is_active.is_(True), KpaDefinition.project_wise.is_(True),
        KpaDefinition.assign_to_pm.is_(True)).order_by(KpaDefinition.code)))


def kpa_role(db, kpa) -> BusinessRole | None:
    """The KPA's own role classification (its Users & Roles role). Kept on the manager's line. A project KPA
    without a role is classified under the "Project Manager" role (only the project's manager gets it)."""
    roles = list(db.scalars(select(BusinessRole).join(RoleKpaMapping, RoleKpaMapping.role_id == BusinessRole.id).where(
        RoleKpaMapping.kpa_id == kpa.id, RoleKpaMapping.is_active.is_(True), BusinessRole.is_active.is_(True),
        BusinessRole.code.startswith("SEC_")).order_by(BusinessRole.name)))
    if roles:
        return roles[0]
    return db.scalar(select(BusinessRole).where(BusinessRole.organization_id == kpa.organization_id, BusinessRole.is_active.is_(True),
                                                BusinessRole.code.startswith("SEC_"), func.lower(BusinessRole.name) == "project manager").limit(1))


def single_project_kpa(kpa) -> bool:
    """A KPA made for one project (e.g. "% of DPMS updates on monthly basis (Caster-IV)"): its name already names the
    project, so the employee line keeps the KPA name as it is."""
    return bool(kpa.assign_to_pm and kpa.pm_scope == "selected" and kpa.name.rstrip().endswith(")"))


GENERIC_SUFFIXES = {"overall", "projects", "project", "plant", "rsp"}


def suffix_of(name: str) -> str | None:
    import re
    m = re.search(r"\(([^()]*)\)\s*$", name or "")
    if not m:
        return None
    s = m.group(1).strip()
    return None if not s or s.casefold() in GENERIC_SUFFIXES else s


def match_proposals(db, org) -> list[dict]:
    """KPAs whose name ends with a project in brackets, with the best matching project of the Project List."""
    import difflib, re
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()  # noqa: E731
    projects = projects_with_pm(db, org)
    cands = []
    for p, m in projects.values():
        if not p.is_active or (m is not None and m.dropped):
            continue
        cands.append((p, m, [norm(x) for x in (p.name, p.short_name, m.project_no if m else None, p.code) if x]))
    names = {e.id: e.full_name or e.employee_number for e in db.scalars(select(Employee).where(Employee.organization_id == org))}
    selected = selected_projects(db, org)
    out = []
    for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == org, KpaDefinition.is_active.is_(True)).order_by(KpaDefinition.code)):
        suffix = suffix_of(k.name)
        if not suffix:
            continue
        s = norm(suffix)
        best, score = None, 0.0
        for p, m, keys in cands:
            for key in keys:
                r = difflib.SequenceMatcher(None, s, key).ratio()
                if s and key and (s in key or key in s):
                    r = max(r, 0.9 if len(s) >= 4 else 0.75)
                if r > score:
                    best, score = (p, m), r
        current = sorted(selected.get(k.id, set()))
        item = {"kpa_id": k.id, "code": k.code, "name": k.name, "suffix": suffix, "assigned_to_pm": bool(k.assign_to_pm),
                "current_project_id": current[0] if len(current) == 1 and k.assign_to_pm and k.pm_scope == "selected" else None,
                "project_id": None, "project": None, "manager": None, "score": round(score, 2)}
        if best and score >= 0.8:  # weaker guesses (e.g. "CDCP-Pkg-3" ≈ "BPP-Pkg -4") are left for the user
            p, m = best
            item.update(project_id=p.id, project=f"{project_label(p, m)} · {p.name}", manager=names.get(p.manager_id))
        out.append(item)
    return out


def apply_matches(db, request, actor, items: list[dict]) -> dict:
    """Make each KPA a Project-Manager KPA of exactly its project. Role mappings are left as they are
    (role holders stop getting the KPA; their old lines stay as history)."""
    from app.services.kpa_library import save_pm_projects
    from app.services.audit import record
    perf.lock(db, actor)
    done = 0
    for it in items:
        k = db.get(KpaDefinition, it["kpa_id"])
        p = db.get(Project, it["project_id"])
        if not k or k.organization_id != actor.organization_id or not p or p.organization_id != actor.organization_id:
            raise HTTPException(404, "KPA or project not found. Reload and try again")
        old = {"project_wise": k.project_wise, "assign_to_pm": k.assign_to_pm, "pm_scope": k.pm_scope}
        k.project_wise, k.assign_to_pm, k.pm_scope, k.updated_by = True, True, "selected", actor.id
        db.flush()
        save_pm_projects(db, request, actor, k, [p.id])
        record(db, request, actor, "project_kpa.matched", k, old, {"project_id": p.id, "project": p.name})
        done += 1
    result = sync(db, request, actor)
    return {"matched": done, **result}


def project_label(project: Project, pm: PmProject | None) -> str:
    """External reference for the current project stage."""
    return pm.business_no if pm else ""


def projects_with_pm(db, org) -> dict[str, tuple[Project, PmProject | None]]:
    return {p.id: (p, m) for p, m in db.execute(
        select(Project, PmProject).outerjoin(PmProject, PmProject.project_id == Project.id).where(Project.organization_id == org))}


def is_ongoing(project: Project, pm: PmProject | None) -> bool:
    if not project.is_active or (pm is not None and pm.dropped):
        return False
    if pm is not None:
        return pm.stage == ONGOING_STAGE
    return (project.lifecycle_status or "").casefold() == "ongoing"


def in_scope(kpa, project: Project, pm: PmProject | None, selected: set[str]) -> bool:
    if not project.is_active or (pm is not None and pm.dropped):
        return False
    if project.actual_completion_date or (pm and (pm.completed_on or pm.stage > ONGOING_STAGE)):
        return False
    if kpa.pm_scope == "selected":
        return project.id in selected
    return is_ongoing(project, pm)


def _norm(s) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def named_project(kpa, candidates: dict) -> str | None:
    """2026-11-28: a KPA whose name ends with a project in brackets, e.g. "Bills processed … (Treatment System-2
    under ZLD)", belongs to that project only. Returns the id of the candidate project it names (best match,
    similarity 0.8 or more), else None (the KPA is generic and applies to every project in its scope)."""
    import difflib
    suffix = _norm(suffix_of(kpa.name))
    if not suffix:
        return None
    best, score = None, 0.0
    for pid, (p, m) in candidates.items():
        for key in (p.name, p.short_name, m.project_no if m else None, p.code):
            key = _norm(key)
            if not key:
                continue
            r = 1.0 if key == suffix else difflib.SequenceMatcher(None, suffix, key).ratio()
            if r < 1.0 and (suffix in key or key in suffix):
                r = max(r, 0.9 if len(suffix) >= 4 else 0.75)
            if r > score:
                best, score = pid, r
    return best if score >= 0.8 else None


def selected_projects(db, org) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for row in db.scalars(select(KpaPmProject).where(KpaPmProject.organization_id == org, KpaPmProject.is_active.is_(True))):
        out.setdefault(row.kpa_id, set()).add(row.project_id)
    return out


def current_manager(db, project: Project) -> Employee | None:
    if not project.manager_id:
        return None
    e = db.get(Employee, project.manager_id)
    if not e or e.organization_id != project.organization_id or e.deleted_at is not None or e.status not in ("Active", "Transferred"):
        return None
    return e


def active_links(db, org, project_ids=None) -> list[ProjectKpaLink]:
    q = select(ProjectKpaLink).where(ProjectKpaLink.organization_id == org, ProjectKpaLink.status == "Active")
    if project_ids is not None:
        q = q.where(ProjectKpaLink.project_id.in_(list(project_ids) or ["-"]))
    return list(db.scalars(q))


def employee_plan_ids(db, org, employee_id) -> set[str]:
    """KPA lines that reach this employee as Project Manager (active or ended: dates decide visibility)."""
    if not employee_id:
        return set()
    return set(db.scalars(select(ProjectKpaLink.plan_id).where(ProjectKpaLink.organization_id == org,
                                                               ProjectKpaLink.employee_id == employee_id)))


def pm_kpa_ids(db, org) -> set[str]:
    return {k.id for k in pm_kpas(db, org)}


# ------------------------------------------------------------------ state
def state(db, org, project_ids=None) -> dict:
    """What should be assigned, compared with what is. Nothing is changed here."""
    kpas = pm_kpas(db, org)
    projects = projects_with_pm(db, org)
    from app.api.v1.monitoring import approval_map, project_amr_category
    from app.models import PmSettings
    approval_values = approval_map(db, list(projects))
    monitoring_settings = db.get(PmSettings, org)
    threshold = float(monitoring_settings.amr_threshold) if monitoring_settings else 30.0
    plant_projects = {pid for pid, (p, m) in projects.items()
                      if project_amr_category(p, m, approval_values.get(pid, {}), threshold) == "Plant Level AMR"}
    selected = selected_projects(db, org)
    links = active_links(db, org)
    by_pair = {(l.project_id, l.kpa_id): l for l in links}
    kpa_ids = {k.id for k in kpas}
    out = {"create": [], "reassign": [], "end": [], "missing_pm": [], "no_role": [], "ok": []}
    roles = {k.id: kpa_role(db, k) for k in kpas}
    for k in kpas:
        if roles[k.id] is None:
            out["no_role"].append({"kpa": k})
    seen = set()
    for k in kpas:
        scoped = {pid: pm_ for pid, pm_ in projects.items() if in_scope(k, pm_[0], pm_[1], selected.get(k.id, set()))}
        own = named_project(k, scoped)  # a KPA that names its project goes to that project's manager only
        for pid, (p, m) in projects.items():
            if project_ids is not None and pid not in project_ids:
                continue
            if pid not in scoped or (own is not None and pid != own):
                continue
            seen.add((pid, k.id))
            manager = current_manager(db, p)
            link = by_pair.get((pid, k.id))
            item = {"kpa": k, "project": p, "pm": m, "manager": manager, "link": link, "role": roles[k.id]}
            requires_manager = pid not in plant_projects or (k.pm_scope == "selected" and pid in selected.get(k.id, set()))
            if link is None:
                if manager is None and requires_manager:
                    out["missing_pm"].append(item)
                elif manager is not None and roles[k.id] is not None:
                    out["create"].append(item)
            elif manager is None and not requires_manager:
                continue
            elif manager is None or link.employee_id != manager.id:
                out["reassign"].append(item)
            else:
                out["ok"].append(item)
    for link in links:
        if project_ids is not None and link.project_id not in project_ids:
            continue
        if (link.project_id, link.kpa_id) in seen:
            continue
        p, m = projects.get(link.project_id, (None, None))
        k = db.get(KpaDefinition, link.kpa_id)
        out["end"].append({"kpa": k, "project": p, "pm": m, "manager": current_manager(db, p) if p else None, "link": link,
                           "role": None, "why": "KPA no longer assigned to Project Managers" if not k or k.id not in kpa_ids
                           else "Project no longer in the KPA's scope"})
    return out


# ------------------------------------------------------------------ links
def _audit(db, request, user, action, entity, new=None, old=None):
    from app.services.audit import record
    record(db, request, user, action, entity, old, new)


def start_date(db, actor, project_id, kpa_id) -> date:
    """A new automatic assignment covers the current financial year (like role assignments), but never
    overlaps a previous manager's line for the same project and KPA."""
    from app.services.kpa_library import role_start
    start = role_start(db, actor)
    last = db.scalar(select(ProjectKpaLink).where(ProjectKpaLink.project_id == project_id, ProjectKpaLink.kpa_id == kpa_id,
                                                  ProjectKpaLink.status == "Ended").order_by(ProjectKpaLink.effective_to.desc()).limit(1))
    if last and last.effective_to and last.effective_to >= start:
        start = last.effective_to + timedelta(days=1)
    return start


def _reusable_plan(db, org, employee_id, kpa_id, project_id, start):
    """A current line the employee already has for this KPA and project (e.g. from the former
    project-specific role): reused so the manager never gets the KPA twice."""
    for plan, assignment in db.execute(select(EmployeeKpaPlan, EmployeeBusinessRole).join(
            EmployeeBusinessRole, EmployeeKpaPlan.assignment_id == EmployeeBusinessRole.id).where(
            EmployeeKpaPlan.organization_id == org, EmployeeKpaPlan.employee_id == employee_id, EmployeeKpaPlan.kpa_id == kpa_id,
            EmployeeBusinessRole.project_id == project_id,
            or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= start))):
        taken = db.scalar(select(ProjectKpaLink.id).where(ProjectKpaLink.plan_id == plan.id, ProjectKpaLink.status == "Active"))
        if not taken:
            return plan, assignment
    return None, None


def create_link(db, request, actor, project: Project, kpa: KpaDefinition, manager: Employee, start: date, reason: str) -> ProjectKpaLink | None:
    org = actor.organization_id
    role = kpa_role(db, kpa)
    if role is None:
        return None
    if db.scalar(select(ProjectKpaLink.id).where(ProjectKpaLink.project_id == project.id, ProjectKpaLink.kpa_id == kpa.id,
                                                 ProjectKpaLink.status == "Active")):
        return None  # one active assignment per project + KPA
    plan, assignment = _reusable_plan(db, org, manager.id, kpa.id, project.id, start)
    reused = plan is not None
    if not reused:
        unit = db.get(MeasurementUnit, kpa.unit_id)
        if not unit or not unit.is_active:
            return None
        assignment = EmployeeBusinessRole(organization_id=org, employee_id=manager.id, role_id=role.id, project_id=project.id,
                                          effective_from=start, source=SOURCE, created_by=actor.id, updated_by=actor.id)
        db.add(assignment)
        db.flush()
        plan = EmployeeKpaPlan(
            organization_id=org, employee_id=manager.id, assignment_id=assignment.id, kpa_id=kpa.id, kpa_code=kpa.code,
            kpa_name=perf.plan_kpa_name(db, kpa, project.id), kpa_description=kpa.description or kpa.name, unit_name=unit.name,
            value_type=(kpa.validation_rules or {}).get("data_type", unit.value_type), aggregation=kpa.aggregation_method or unit.aggregation,
            evidence_required=kpa.evidence_required, validation_rules=kpa.validation_rules, effective_from=start,
            created_by=actor.id, updated_by=actor.id)
        db.add(plan)
        db.flush()
        perf.history(db, request, actor, plan, "kpa.pm_assigned", f"Project Manager of {project.name} (Project Monitoring)",
                     perf.serialize(plan))
    link = ProjectKpaLink(organization_id=org, project_id=project.id, kpa_id=kpa.id, employee_id=manager.id,
                          assignment_id=assignment.id, plan_id=plan.id, effective_from=max(start, plan.effective_from),
                          status="Active", reason=reason + (" (existing KPA line reused)" if reused else ""),
                          created_by=actor.id, updated_by=actor.id)
    db.add(link)
    db.flush()
    _audit(db, request, actor, "project_kpa.assigned", link, {
        "project_id": project.id, "project": project.name, "kpa": kpa.code, "employee_id": manager.id,
        "employee": manager.full_name or manager.employee_number, "from": link.effective_from.isoformat(), "reused_line": reused})
    apply_targets_for_link(db, request, actor, link)
    return link


def end_link(db, request, actor, link: ProjectKpaLink, last_day: date, why: str):
    if last_day < link.effective_from:
        raise HTTPException(422, f"The effective date must be after {link.effective_from.isoformat()} (when the current assignment started)")
    link.status, link.effective_to = "Ended", last_day
    link.ended_reason, link.ended_by, link.ended_at, link.updated_by = why[:2000], actor.id, utcnow(), actor.id
    plan = db.get(EmployeeKpaPlan, link.plan_id)
    if plan and (plan.effective_to is None or plan.effective_to > last_day):
        plan.effective_to, plan.updated_by = max(last_day, plan.effective_from), actor.id
        perf.history(db, request, actor, plan, "kpa.pm_ended", why, {"effective_to": plan.effective_to.isoformat()})
    assignment = db.get(EmployeeBusinessRole, link.assignment_id)
    if assignment and assignment.source == SOURCE and (assignment.effective_to is None or assignment.effective_to > last_day):
        assignment.effective_to, assignment.updated_by = max(last_day, assignment.effective_from), actor.id
    db.flush()
    _audit(db, request, actor, "project_kpa.ended", link, {"effective_to": last_day.isoformat(), "reason": why}, {"status": "Active"})


def exception_message(s: dict) -> str | None:
    """Describe current exceptions, rather than stale saved project names."""
    parts = []
    if s["missing_pm"]:
        names = sorted({i["project"].name for i in s["missing_pm"]})
        parts.append(f"{len(names)} project(s) without a Project Manager: " + ", ".join(names[:5]) + ("…" if len(names) > 5 else ""))
    if s["reassign"]:
        parts.append(f"{len(s['reassign'])} project KPA(s) have no Project Manager any more (removed in Project Monitoring)")
    if s["end"]:
        parts.append(f"{len(s['end'])} project KPA assignment(s) are out of scope")
    return "; ".join(parts) + ". Open Target Management → Project KPAs." if parts else None


def sync(db, request, actor, project_ids=None, notify_admins=True) -> dict:
    """Create the missing automatic assignments (idempotent). Reassignments wait for an administrator."""
    s = state(db, actor.organization_id, project_ids)
    created = 0
    for item in s["create"]:
        start = start_date(db, actor, item["project"].id, item["kpa"].id)
        if create_link(db, request, actor, item["project"], item["kpa"], item["manager"], start,
                       "Automatic: Project Manager in Project Monitoring"):
            created += 1
    # A changed Project Manager takes over automatically (user, 2026-11-21): the previous manager's line ends the day
    # before (their targets and actuals stay with them) and the new manager's line starts today.
    moved = 0
    day = perf.today(db, actor)
    for item in list(s["reassign"]):
        if item["manager"] is None:
            continue  # manager removed without a successor: stays an exception for the administrator
        link = item["link"]
        last = max(day - timedelta(days=1), link.effective_from)
        end_link(db, request, actor, link, last, "Project Manager changed in Project Monitoring (automatic)")
        start = last + timedelta(days=1) if last < day else day
        if create_link(db, request, actor, item["project"], item["kpa"], item["manager"], start,
                       "Automatic: Project Manager changed in Project Monitoring"):
            moved += 1
        s["reassign"].remove(item)
    # 2026-11-28 (user): project KPAs show only to the Project Manager of the project they belong to. An assignment
    # outside the KPA's scope (e.g. a KPA naming one project given for another project) ends automatically.
    ended, ended_plans = 0, set()
    for item in list(s["end"]):
        if item.get("why") == "Project no longer in the KPA's scope" and item["link"] is not None:
            link = item["link"]
            end_link(db, request, actor, link, max(day - timedelta(days=1), link.effective_from),
                     "Not this KPA's project: project KPAs go only to the manager of their own project (automatic)")
            ended += 1
            ended_plans.add(link.plan_id)
            s["end"].remove(item)
    stray = retire_stray_lines(db, request, actor, ended_plans)
    if notify_admins and (s["missing_pm"] or s["reassign"] or s["end"]):
        from app.services.tenancy import notify
        notify(db, actor.organization_id, "company_admin", "project_kpa_exceptions", "Project KPA assignments need attention",
               exception_message(s))
    return {"created": created, "moved": moved, "missing_pm": len(s["missing_pm"]), "reassign": len(s["reassign"]), "end": len(s["end"]),
            "no_role": len(s["no_role"]), "ended_out_of_scope": ended, **stray}


def retire_stray_lines(db, request, actor, also=()) -> dict:
    """KPA lines of Project-Manager KPAs that are not the line of a current project assignment — lines from the
    role route (everyone holding the role got the KPA) or from an assignment that has ended. A line on which
    nothing was ever reported (no actual, no evidence, never submitted) is removed with its monthly rows; a line
    with reported values is closed yesterday and stays as history. Lines of current assignments are untouched."""
    from app.models import MonthlyPerformance, PerformanceEvidence
    org = actor.organization_id
    kpa_ids = pm_kpa_ids(db, org)
    if not kpa_ids:
        return {"stray_removed": 0, "stray_closed": 0}
    day = perf.today(db, actor)
    valid = set(db.scalars(select(ProjectKpaLink.plan_id).where(ProjectKpaLink.organization_id == org, ProjectKpaLink.status == "Active")))
    stray = [p for p in db.scalars(select(EmployeeKpaPlan).where(
        EmployeeKpaPlan.organization_id == org, EmployeeKpaPlan.kpa_id.in_(list(kpa_ids)),
        or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= day, EmployeeKpaPlan.id.in_(list(also) or ["-"])))) if p.id not in valid]
    if not stray:
        return {"stray_removed": 0, "stray_closed": 0}
    ids = [p.id for p in stray]
    used = set()
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        used |= set(db.scalars(select(MonthlyPerformance.plan_id).where(MonthlyPerformance.plan_id.in_(part), or_(
            func.coalesce(MonthlyPerformance.actual, "") != "",
            MonthlyPerformance.workflow_status.in_(("Submitted", "Resubmitted", "Under Review", "Approved", "Locked", "Returned"))))))
        used |= set(db.scalars(select(MonthlyPerformance.plan_id).join(
            PerformanceEvidence, PerformanceEvidence.monthly_id == MonthlyPerformance.id).where(MonthlyPerformance.plan_id.in_(part))))
    closed = 0
    for p in stray:
        if p.id in used and (p.effective_to is None or p.effective_to >= day):
            last = max(day - timedelta(days=1), p.effective_from)
            p.effective_to, p.updated_by = last, actor.id
            perf.history(db, request, actor, p, "kpa.pm_stray_closed",
                         "Not a current Project-Manager assignment of this KPA: closed, reported values kept", {"effective_to": last.isoformat()})
            closed += 1
    remove = [p.id for p in stray if p.id not in used]
    if remove:
        from app.services.evidence_files import base_dir
        from app.services.kpa_library import forget
        from app.services.kpa_purge import delete_linked
        db.flush()
        _, deleted = delete_linked(db.connection(), {"employee_kpa_plans": set(remove)}, str(base_dir()))
        forget(db, deleted)
        _audit(db, request, actor, "project_kpa.stray_lines_removed", db.get(KpaDefinition, stray[0].kpa_id),
               {"removed": len(remove), "closed": closed})
    db.flush()
    return {"stray_removed": len(remove), "stray_closed": closed}


def safe_sync(db, request, actor, project_ids=None):
    """Used from My KPA and Project Monitoring saves. Only creates missing automatic assignments."""
    return sync(db, request, actor, project_ids)


def reassign(db, request, actor, project_id: str, kpa_id: str | None, effective: date, reason: str) -> dict:
    """Apply pending reassignments / ends for one project (or one KPA of it) from `effective`."""
    if not reason.strip():
        raise HTTPException(422, "Give the reason for the reassignment")
    perf.lock(db, actor)
    s = state(db, actor.organization_id, {project_id})
    items = [(i, False) for i in s["reassign"]] + [(i, True) for i in s["end"]]
    items = [(i, e) for i, e in items if kpa_id is None or i["link"].kpa_id == kpa_id]
    if not items:
        raise HTTPException(409, "Nothing to reassign for this project: the assignments already match Project Monitoring")
    moved = ended = 0
    for item, is_end in items:
        link = item["link"]
        if effective <= link.effective_from:
            raise HTTPException(422, f"The effective date must be after {link.effective_from.isoformat()} (when the current assignment started)")
        why = (("Ended: " + item.get("why", "out of scope")) if is_end else "Project Manager changed in Project Monitoring") + f". {reason.strip()}"
        end_link(db, request, actor, link, effective - timedelta(days=1), why)
        if is_end:
            ended += 1
            continue
        if item["manager"] is not None:
            new = create_link(db, request, actor, item["project"], item["kpa"], item["manager"], effective,
                              f"Reassigned from the previous Project Manager. {reason.strip()}")
            if new:
                moved += 1
        else:
            ended += 1
    return {"reassigned": moved, "ended": ended}


# ------------------------------------------------------------------ targets
def target_snapshot(t: ProjectKpaTarget) -> dict:
    from app.services.role_targets import fmt_weight
    return {"target_type": t.target_type, "target_value": t.target_value, "unit": t.unit, "frequency": t.frequency,
            "weightage": fmt_weight(t.weightage), "measurement_method": t.measurement_method,
            "effective_from": t.effective_from.isoformat(), "effective_to": t.effective_to.isoformat() if t.effective_to else None,
            "remarks": t.remarks, "status": t.status}


def target_history(db, actor, t, action, old, new, reason=None):
    db.add(ProjectKpaTargetHistory(target_id=t.id, action=action, old=old, new=new, reason=reason, actor_id=actor.id,
                                   actor_name=actor.full_name or ""))


def save_target(db, request, a, data, existing: ProjectKpaTarget | None = None) -> ProjectKpaTarget:
    """Create or change a project KPA target (Draft). Approved values stay applied until re-approved."""
    from app.services import role_targets as rt
    a.need("targets.rkt.manage", "Your role cannot set project KPA targets")
    perf.lock(db, a.user)
    cycle = rt.cycle_of(db, a, data.cycle_id)
    kpa = db.get(KpaDefinition, data.kpa_id)
    project = db.get(Project, data.project_id)
    if not kpa or kpa.organization_id != a.org or not project or project.organization_id != a.org:
        raise HTTPException(404, "KPA or project not found")
    if not (kpa.project_wise and kpa.assign_to_pm):
        raise HTTPException(422, "Project targets are for project-wise KPAs assigned to Project Managers")
    start = data.effective_from or cycle.start_date
    rt.validate_values(data.target_type, data.target_value, data.measurement_method, data.frequency, "Optional", start,
                       data.effective_to, cycle)
    weight = rt.money(data.weightage)
    t = existing or db.scalar(select(ProjectKpaTarget).where(ProjectKpaTarget.cycle_id == cycle.id, ProjectKpaTarget.project_id == project.id,
                                                             ProjectKpaTarget.kpa_id == kpa.id))
    if t is not None and existing is None and data.version is None:
        raise HTTPException(409, "A target already exists for this project, KPA and year. Open it to change it")
    if t is not None and data.version is not None and t.version != data.version:
        raise HTTPException(409, "This target was changed by someone else. Reload and try again")
    old = target_snapshot(t) if t else None
    unit = (data.unit or rt.unit_name(db, kpa))[:60]
    with db.no_autoflush:
        if t is None:
            t = ProjectKpaTarget(organization_id=a.org, cycle_id=cycle.id, project_id=project.id, kpa_id=kpa.id, created_by=a.user.id)
            db.add(t)
        t.target_type, t.target_value, t.unit = data.target_type, data.target_value.strip()[:200], unit
        t.frequency, t.weightage, t.measurement_method = data.frequency, weight, (data.measurement_method or "").strip()
        t.effective_from, t.effective_to, t.remarks = start, data.effective_to, (data.remarks or "").strip()[:2000]
        t.status, t.updated_by = "Draft", a.user.id
    db.flush()
    target_history(db, a.user, t, "created" if old is None else "changed", old, target_snapshot(t), data.reason or None)
    _audit(db, request, a.user, "project_kpa_target.saved", t, target_snapshot(t), old)
    return t


def approve_target(db, request, a, t: ProjectKpaTarget, remarks="") -> int:
    a.need("targets.rkt.approve", "Your role cannot approve targets")
    if t.status != "Draft":
        raise HTTPException(409, "Only a draft target can be approved")
    if t.updated_by == a.user.id and not a.admin and not a.override:
        raise HTTPException(403, "A target must be approved by someone other than the person who set it (or an administrator)")
    old = target_snapshot(t)
    t.status, t.revision_no = "Approved", (t.revision_no or 0) + 1
    t.approved_values, t.approved_by, t.approved_at, t.updated_by = target_snapshot(t), a.user.id, utcnow(), a.user.id
    db.flush()
    target_history(db, a.user, t, "approved", old, target_snapshot(t), remarks or None)
    _audit(db, request, a.user, "project_kpa_target.approved", t, target_snapshot(t), old)
    return apply_target(db, request, a, t)


def deactivate_target(db, request, a, t: ProjectKpaTarget, reason: str):
    a.need("targets.rkt.approve", "Your role cannot deactivate targets")
    if not reason.strip():
        raise HTTPException(422, "Give the reason")
    old = target_snapshot(t)
    t.status, t.updated_by = "Inactive", a.user.id
    db.flush()
    target_history(db, a.user, t, "deactivated", old, target_snapshot(t), reason)
    _audit(db, request, a.user, "project_kpa_target.deactivated", t, {"reason": reason}, old)


def apply_target(db, request, a, t: ProjectKpaTarget) -> int:
    """Write the approved values to every Project Manager line of the project + KPA in the year."""
    if t.status != "Approved" or not t.approved_values:
        return 0
    cycle = db.get(AppraisalCycle, t.cycle_id)
    n = 0
    for link in db.scalars(select(ProjectKpaLink).where(ProjectKpaLink.project_id == t.project_id, ProjectKpaLink.kpa_id == t.kpa_id,
                                                        ProjectKpaLink.organization_id == t.organization_id)):
        if _write(db, request, a, t, link, cycle):
            n += 1
    return n


def _write(db, request, a, t: ProjectKpaTarget, link: ProjectKpaLink, cycle) -> bool:
    from app.services import role_targets as rt
    v = t.approved_values
    start = max(date.fromisoformat(v["effective_from"]), cycle.start_date, link.effective_from)
    ends = [d for d in (date.fromisoformat(v["effective_to"]) if v.get("effective_to") else None, link.effective_to, cycle.end_date) if d]
    end = min(ends) if ends else None
    if end and end < start:
        return False
    plan = db.get(EmployeeKpaPlan, link.plan_id)
    if not plan:
        return False
    rt.write_targets(db, request, a, plan, cycle, v["target_value"], Decimal(v["weightage"]), v["frequency"], start=start, end=end,
                     note=f"From Project KPA Targets (revision {t.revision_no})")
    return True


def apply_targets_for_link(db, request, actor, link: ProjectKpaLink):
    from app.services.role_targets import Access
    targets = list(db.scalars(select(ProjectKpaTarget).where(ProjectKpaTarget.project_id == link.project_id,
                                                             ProjectKpaTarget.kpa_id == link.kpa_id, ProjectKpaTarget.status == "Approved")))
    if not targets:
        return
    a = Access(db, actor)
    for t in targets:
        _write(db, request, a, t, link, db.get(AppraisalCycle, t.cycle_id))


def managed_plan(db, plan_id, cycle_id=None) -> bool:
    """True when the line's target comes from an approved project KPA target (locked elsewhere)."""
    link = db.scalar(select(ProjectKpaLink).where(ProjectKpaLink.plan_id == plan_id).limit(1))
    if not link:
        return False
    q = select(ProjectKpaTarget.id).where(ProjectKpaTarget.project_id == link.project_id, ProjectKpaTarget.kpa_id == link.kpa_id,
                                          ProjectKpaTarget.status == "Approved")
    if cycle_id:
        q = q.where(ProjectKpaTarget.cycle_id == cycle_id)
    return db.scalar(q.limit(1)) is not None


# ------------------------------------------------------------------ views
def _names(db, org):
    return {e.id: e for e in db.scalars(select(Employee).where(Employee.organization_id == org))}


def _user_names(db, org):
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.organization_id == org))}


def project_rows(db, org, cycle: AppraisalCycle | None) -> list[dict]:
    """Project → Project Manager → KPA → target → status, one row per project + KPA in scope (plus
    out-of-scope active links and existing targets)."""
    from app.services.role_targets import fmt_weight
    s = state(db, org)
    employees = _names(db, org)
    users = _user_names(db, org)
    targets = {}
    if cycle:
        targets = {(t.project_id, t.kpa_id): t for t in db.scalars(select(ProjectKpaTarget).where(ProjectKpaTarget.cycle_id == cycle.id))}
    units = {u.id: u.name for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id == org))}
    rows, seen = [], set()

    def emp(eid):
        e = employees.get(eid) if eid else None
        return {"id": e.id, "name": e.full_name or e.employee_number, "number": e.employee_number, "department_id": e.department_id} if e else None

    def row(item, status, note=""):
        k, p, m, link, manager = item["kpa"], item["project"], item.get("pm"), item.get("link"), item.get("manager")
        if not k or not p:
            return
        seen.add((p.id, k.id))
        t = targets.get((p.id, k.id))
        role = item.get("role") or kpa_role(db, k)
        rows.append({
            "project_id": p.id, "project_code": project_label(p, m), "project_name": p.name, "project_department_id": p.department_id,
            "kpa_id": k.id, "kpa_code": k.code, "kpa_name": k.name, "uom": units.get(k.unit_id, ""), "role_id": role.id if role else None,
            "role_name": role.name if role else None, "manager": emp(manager.id) if manager else None,
            "assigned": emp(link.employee_id) if link else None, "link_id": link.id if link else None,
            "link_from": link.effective_from.isoformat() if link else None, "plan_id": link.plan_id if link else None,
            "assignment_status": status, "note": note,
            "target": None if not t else {
                "id": t.id, "version": t.version, "status": t.status, "target_type": t.target_type, "target_value": t.target_value,
                "unit": t.unit, "frequency": t.frequency, "weightage": fmt_weight(t.weightage), "measurement_method": t.measurement_method,
                "effective_from": t.effective_from.isoformat(), "effective_to": t.effective_to.isoformat() if t.effective_to else None,
                "remarks": t.remarks, "revision_no": t.revision_no, "approved": t.approved_values,
                "approved_by": users.get(t.approved_by), "approved_at": t.approved_at.isoformat() if t.approved_at else None,
                "updated_by": users.get(t.updated_by), "updated_at": t.updated_at.isoformat() if t.updated_at else None},
        })

    for item in s["ok"]:
        row(item, "Assigned")
    for item in s["create"]:
        row(item, "Pending assignment", "Assigned automatically on the next refresh")
    for item in s["missing_pm"]:
        row(item, "No Project Manager", "Set the Project Manager in Project Monitoring")
    for item in s["reassign"]:
        row(item, "Reassignment required", "The Project Manager was removed in Project Monitoring: set a new one (the KPA then moves automatically)")
    for item in s["end"]:
        row(item, "Out of scope", item.get("why", ""))
    for (pid, kid), t in targets.items():
        if (pid, kid) in seen:
            continue
        p, k = db.get(Project, pid), db.get(KpaDefinition, kid)
        if p and k:
            row({"kpa": k, "project": p, "pm": db.get(PmProject, pid), "manager": current_manager(db, p), "link": None}, "Not in scope",
                "Target kept; the KPA no longer applies to this project")
    for item in s["no_role"]:
        k = item["kpa"]
        rows.append({"project_id": None, "project_code": "", "project_name": "", "project_department_id": None, "kpa_id": k.id,
                     "kpa_code": k.code, "kpa_name": k.name, "uom": units.get(k.unit_id, ""), "role_id": None, "role_name": None,
                     "manager": None, "assigned": None, "link_id": None, "link_from": None, "plan_id": None,
                     "assignment_status": "KPA has no role", "note": "Give the KPA a role in the KPA Library (its classification)",
                     "target": None})
    rows.sort(key=lambda r: (r["project_name"] or "~", r["kpa_code"]))
    return rows


def link_history(db, org, project_id=None) -> list[dict]:
    employees = _names(db, org)
    users = _user_names(db, org)
    q = select(ProjectKpaLink).where(ProjectKpaLink.organization_id == org).order_by(ProjectKpaLink.created_at.desc())
    if project_id:
        q = q.where(ProjectKpaLink.project_id == project_id)
    out = []
    for l in db.scalars(q.limit(1000)):
        e = employees.get(l.employee_id)
        p = db.get(Project, l.project_id)
        k = db.get(KpaDefinition, l.kpa_id)
        out.append({"id": l.id, "project": p.name if p else "", "kpa": f"{k.code} · {k.name}" if k else "", "employee":
                    (e.full_name or e.employee_number) if e else "", "from": l.effective_from.isoformat(),
                    "to": l.effective_to.isoformat() if l.effective_to else None, "status": l.status, "reason": l.reason,
                    "ended_reason": l.ended_reason, "by": users.get(l.created_by), "ended_by": users.get(l.ended_by)})
    return out
