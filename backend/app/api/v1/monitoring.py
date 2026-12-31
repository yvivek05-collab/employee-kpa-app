"""Project Monitoring, stage 1: project lifecycle, approval processes and administration.

Follows the Project Monitoring draft (routers/projects.py, domain.py): same lifecycle,
37 default approval processes, routes, clearance / send-back / drop rules, report cost,
AMR category, delay and FY status. Differences, because the module lives inside the suite:
* users and roles are the company's own (Users & Roles); permissions are "pm.<window>.<action>";
* projects are the company's shared Project List; monitoring data sits in pm_projects;
* the project manager is an employee; amounts are ₹ crore (project cost is stored in ₹).
"""
from __future__ import annotations

import re
import uuid
from datetime import date
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field, field_validator
from sqlalchemy import select, func, or_
from app.services.department_directory import department_choices
from app.api.v1.auth import ok
from app.core.permissions import current_user, scopes
from app.db.session import get_db
from app.models import (
    Employee, Organization, OrganizationNode, Permission, Project, ProjectAssignment, ProjectStatus, Role, RolePermission,
    PmApprovalValue, PmHistory, PmProgressLog, PmProject, PmSettings, PmWorkflowStep,
)
from app.schemas.foundation import Input
from app.services import performance
from app.services.audit import record
from app.services import monitoring_rules as R
from app.services.monitoring_progress import project_progress
from app.services.monitoring_capex import seed_project_capex

router = APIRouter(prefix="/monitoring", tags=["Project Monitoring"])
CRORE = Decimal(10_000_000)


# ------------------------------------------------------------------ access
# Planning rights (2026-11-19): the Project Manager of a project, and anyone Admin grants planning access,
# may view the project and create / edit its S-Curve plans and CAPEX (draft plans: own project rows; actuals).
PLANNER_SPEC = {"scurve": "vce", "capex": "vce", "dashboard": "v", "progress_summary": "v", "ongoing": "v", "projects": "v", "contracts": "v"}
PLANNER_CODES = {R.code(w, {"v": "view", "c": "create", "e": "edit"}[ch]) for w, letters in PLANNER_SPEC.items() for ch in letters}


class Access:
    def __init__(self, db, user):
        self.user = user
        self.admin = bool(user.is_super_admin) or "organization" in scopes(user, "admin.users")
        codes = {p.permission.code for g in user.grants for p in g.role.permissions if p.permission.code.startswith("pm.")}
        self.role_codes = codes
        self.all_projects = self.admin or R.ALL_PROJECTS in codes
        self.employee_id = user.employee_id
        self.name = user.full_name
        today = performance.today(db, user)
        self.today = today
        mine: set[str] = set()
        if self.employee_id:
            mine |= set(db.scalars(select(Project.id).where(
                Project.organization_id == user.organization_id,
                or_(Project.manager_id == self.employee_id, Project.head_id == self.employee_id,
                    Project.spoc_id == self.employee_id))))
            mine |= set(db.scalars(select(ProjectAssignment.project_id).where(
                ProjectAssignment.organization_id == user.organization_id,
                ProjectAssignment.employee_id == self.employee_id,
                ProjectAssignment.status == "Active",
                ProjectAssignment.effective_from <= today,
                or_(ProjectAssignment.effective_to.is_(None), ProjectAssignment.effective_to >= today))))
        self.role_mine = set(mine)
        # Planning scope: projects I manage + Admin's planning-access grants (project_id NULL = every project).
        from app.models import PmPlanningAccess
        managed = set(db.scalars(select(Project.id).where(Project.organization_id == user.organization_id,
                                                          Project.manager_id == self.employee_id))) if self.employee_id else set()
        grants = list(db.scalars(select(PmPlanningAccess.project_id).where(PmPlanningAccess.organization_id == user.organization_id,
                                                                           PmPlanningAccess.user_id == user.id, PmPlanningAccess.is_active.is_(True))))
        self.planner_all = any(g is None for g in grants)
        self.planner_projects = managed | {g for g in grants if g}
        self.planner = self.planner_all or bool(self.planner_projects)
        self.codes = set(R.ALL_CODES) if self.admin else codes | (PLANNER_CODES if self.planner else set())
        self.mine = mine | self.planner_projects

    def has(self, permission: str) -> bool:
        return self.admin or permission in self.codes

    def need(self, window: str, action: str):
        if not self.has(R.code(window, action)):
            raise HTTPException(403, f"Your role does not have '{action}' permission on {window.replace('_', ' ')}")

    def manages(self, project_id: str) -> bool:
        return self.all_projects or self.planner_all or project_id in self.mine

    def plans(self, project_id: str) -> bool:
        """Planning scope of a project (Project Manager or Admin's planning-access grant)."""
        return self.admin or self.planner_all or project_id in self.planner_projects

    def can_on(self, project_id: str, window: str, action: str) -> bool:
        c = R.code(window, action)
        if self.admin:
            return True
        if c in self.role_codes and (self.all_projects or project_id in self.role_mine):
            return True
        return c in PLANNER_CODES and self.plans(project_id)

    def need_on(self, project_id: str, window: str, action: str):
        self.need(window, action)
        if not self.can_on(project_id, window, action):
            raise HTTPException(403, "This project is not assigned to you")


def access(user=Depends(current_user), db=Depends(get_db, scope="function")):
    a = Access(db, user)
    if not a.codes:
        raise HTTPException(403, "Your role has no access to Project Monitoring")
    return a


# ------------------------------------------------------------------ settings, steps, records
def settings_of(db, org_id) -> PmSettings:
    row = db.get(PmSettings, org_id)
    if not row:
        row = PmSettings(organization_id=org_id, amr_threshold=Decimal(30), id_prefix="RSP",
                         lock_backdated=True, appendix_lock_after_publish=True, dpr_backdate_days=3, lock_be=False, lock_re=False,
                         notesheet_retention_days=30)
        db.add(row)
        db.flush()
    return row


def ensure_steps(db, org_id):
    if db.scalar(select(func.count()).select_from(PmWorkflowStep).where(PmWorkflowStep.organization_id == org_id)):
        return
    sort = 0
    for stage_key, steps in R.DEFAULT_STEPS.items():
        for no, key, name, routes, field in steps:
            sort += 10
            db.add(PmWorkflowStep(organization_id=org_id, key=key, stage_key=stage_key, no=no, name=name,
                                  plant="plant" in routes, corporate="corporate" in routes, board="board" in routes,
                                  data_field=field, active=True, sort=sort, system=key in R.SYSTEM_STEPS))
    db.flush()


def steps_by_stage(db, org_id, include_inactive=False) -> dict[int, list[PmWorkflowStep]]:
    ensure_steps(db, org_id)
    q = select(PmWorkflowStep).where(PmWorkflowStep.organization_id == org_id)
    if not include_inactive:
        q = q.where(PmWorkflowStep.active.is_(True))
    out: dict[int, list] = {s: [] for s in R.STAGE_KEY_TO_STAGE.values()}
    for s in db.scalars(q.order_by(PmWorkflowStep.sort, PmWorkflowStep.no)):
        out[R.STAGE_KEY_TO_STAGE[s.stage_key]].append(s)
    return out


def route_on(step, route) -> bool:
    return bool(getattr(step, route, False))


def next_no(db, org_id, prefix, today) -> str:
    base = f"{prefix}/Proj/{R.fy_long(today)}/"
    seqs = [int(n.rsplit("/", 1)[-1]) for n in db.scalars(select(PmProject.project_no).where(
        PmProject.organization_id == org_id, PmProject.project_no.like(base + "%"))) if n.rsplit("/", 1)[-1].isdigit()]
    return R.project_code(prefix, R.fy_long(today), max(seqs, default=0) + 1)


def cost_cr(project) -> float:
    return float(project.project_value / CRORE) if project.project_value is not None else 0.0


def materialize(db, org_id, today):
    """Give every Project List project a monitoring record (stage taken from its phase)."""
    have = set(db.scalars(select(PmProject.project_id).where(PmProject.organization_id == org_id)))
    rows = [p for p in db.scalars(select(Project).where(Project.organization_id == org_id, Project.is_active.is_(True))
                                  .order_by(Project.created_at, Project.name)) if p.id not in have]
    if not rows:
        return
    performance.lock(db, type("U", (), {"organization_id": org_id})())
    st = settings_of(db, org_id)
    closed = {s.id for s in db.scalars(select(ProjectStatus).where(ProjectStatus.organization_id == org_id,
                                                                    ProjectStatus.is_closed.is_(True)))}
    for p in rows:
        if db.get(PmProject, p.id):
            continue
        stage = R.stage_from_project(p, p.status_id in closed)
        db.add(PmProject(project_id=p.id, organization_id=org_id, project_no=next_no(db, org_id, st.id_prefix, today),
                         stage=stage, route=R.default_route(cost_cr(p), float(st.amr_threshold)), dropped=False,
                         delay_reason="", progress=Decimal(100 if stage >= R.COMPLETED else 0),
                         registered_on=(p.created_at.date() if p.created_at else today),
                         completed_on=p.actual_completion_date if stage >= R.COMPLETED else None))
        db.flush()


def approval_map(db, ids) -> dict:
    out: dict = {}
    if not ids:
        return out
    for v in db.scalars(select(PmApprovalValue).where(PmApprovalValue.project_id.in_(ids))):
        out.setdefault(v.project_id, {})[v.step_key] = v
    return out


def missing(steps, stage, route, values) -> list:
    return [s for s in steps.get(stage, []) if route_on(s, route) and not R.step_done(s, values.get(s.key))]


def can_advance(a: Access, pm: PmProject) -> tuple[bool, str]:
    spec = R.ADVANCE_PERM.get(pm.stage)
    if not spec:
        return False, ""
    w, act, needs_assign = spec
    if not a.has(R.code(w, act)):
        return False, "Not permitted for your role"
    if needs_assign and not a.manages(pm.project_id):
        return False, "Project not assigned to you"
    return True, ""


def editable_stages(a: Access, pm: PmProject) -> list[int]:
    if pm.dropped or pm.stage >= R.ARCHIVED:
        return []
    out = []
    for st in (R.FORMULATION, R.STAGE1, R.TENDERING, R.STAGE2):
        if st > max(pm.stage, R.FORMULATION) and pm.stage < R.ONGOING:
            continue
        w = R.STAGE_WINDOW[st]
        if (a.has(R.code(w, "edit")) and a.manages(pm.project_id)) or (st in (R.STAGE1, R.STAGE2) and a.has(R.code(w, "approve"))):
            out.append(st)
    return out


def build_ctx(db, a: Access, pairs) -> dict:
    org = a.user.organization_id
    ids = [p.id for p, _ in pairs]
    emp_ids = {p.manager_id for p, _ in pairs if p.manager_id}
    dept_ids = {p.department_id for p, _ in pairs if p.department_id}
    parent_ids = {m.parent_id for _, m in pairs if m.parent_id}
    return {
        "settings": settings_of(db, org),
        "steps": steps_by_stage(db, org),
        "approvals": approval_map(db, ids),
        "names": {e.id: e.full_name or e.employee_number for e in db.scalars(select(Employee).where(Employee.id.in_(emp_ids)))} if emp_ids else {},
        "depts": {n.id: n.name for n in db.scalars(select(OrganizationNode).where(OrganizationNode.id.in_(dept_ids)))} if dept_ids else {},
        "codes": {m.project_id: m.business_no for m in db.scalars(select(PmProject).where(PmProject.project_id.in_(parent_ids)))} if parent_ids else {},
        "children": dict(db.execute(select(PmProject.parent_id, func.count()).where(
            PmProject.organization_id == org, PmProject.parent_id.is_not(None)).group_by(PmProject.parent_id)).all()),
        "last": dict(db.execute(select(PmHistory.project_id, func.max(PmHistory.on_date)).where(
            PmHistory.organization_id == org).group_by(PmHistory.project_id)).all()),
        "plans": project_progress(db, R.fy_short(a.today), ids, a.today),
        "fy": R.fy_short(a.today),
    }


def iso(d):
    return d.isoformat() if d else None


# ------------------------------------------------------------------ PR / PO number, monitoring gate (2026-11-19)
# 2026-11-20: the contract effective date alone releases a project. Corporate AMR projects (gross cost
# >= the AMR threshold, 30 Cr) are then monitored; Plant Level AMR projects only once Admin selects them.
GATE_FIELDS = [("effective_date", "Contract effective date")]
FIELD_LABELS = {"stage2_date": "Stage-II approval date", "stage2_cost": "Stage-II approved cost", "loa_date": "LOA date",
                "effective_date": "Contract effective date", "base_cost": "Base cost", "net_itc": "Net of ITC"}


def gate_values(p: Project, values: dict) -> dict:
    """Approval / contract details Project MM enters (Stage-II values live in the Stage-2 approval processes)."""
    s2, cost = values.get("stage2_approval"), values.get("stage2_cost")
    return {"stage2_date": s2.on_date if s2 else None, "stage2_cost": float(cost.gross) if cost and cost.gross is not None else None,
            "loa_date": p.loa_date, "effective_date": p.start_date}


def gross_cost_cr(p: Project, values: dict) -> tuple[float, str]:
    """Gross cost in ₹ crore: Base cost + Net of ITC (Project Master / Approval & Contract Data); until those are
    entered, the latest approved stage cost (Stage-2, Stage-1, Formulation) or the registered estimate."""
    if p.base_value is not None and p.input_tax is not None:
        return float((p.base_value + p.input_tax) / CRORE), "Base cost + Net of ITC"
    return R.effective_cost(values, cost_cr(p))


def project_amr_category(p: Project, pm: PmProject, values: dict, threshold: float) -> str:
    if p.contract_type in ("COM", "BOM", "BOO"):
        return "Corporate AMR" if (pm.route if pm else R.default_route(gross_cost_cr(p, values)[0], threshold)) in ("corporate", "board") else "Plant Level AMR"
    return R.category(gross_cost_cr(p, values)[0], threshold)


def selection_label(threshold: float) -> str:
    return f"Admin selection for monitoring (Plant Level AMR, gross cost below {threshold:g} Cr)"


def gate_missing(p: Project, values: dict, pm: PmProject | None = None, threshold: float | None = None) -> list[str]:
    """What still keeps a project out of Project Monitoring. With pm and threshold, a Plant Level AMR project
    also needs Admin's selection."""
    g = gate_values(p, values)
    out = [label for key, label in GATE_FIELDS if g[key] is None]
    if p.contract_type == "EPC" and (p.base_value is None or p.input_tax is None):
        out.append("EPC base cost and Net of ITC")
    if pm is not None and threshold is not None and not out and not pm.monitor_selected \
            and project_amr_category(p, pm, values, threshold) == "Plant Level AMR":
        out.append(selection_label(threshold))
    return out


def monitor_missing(db, p: Project, pm: PmProject, values: dict) -> list[str]:
    if pm.admin_released:
        return []
    return gate_missing(p, values, pm, float(settings_of(db, p.organization_id).amr_threshold))


def contract_signed(p: Project) -> bool:
    return bool(p.loa_date and p.start_date)


def display_no(p: Project, pm: PmProject) -> str:
    return pm.business_no



def released(db, p: Project, pm: PmProject, values: dict) -> bool:
    """In Project Monitoring: contract effective date saved (and, below 30 Cr, selected by Admin), or Admin released it."""
    return not pm.dropped and not monitor_missing(db, p, pm, values)


def require_monitorable(db, a: "Access", pid: str):
    """Monitoring entries (S-Curve, DPR, Safety, PPM) need the project released for monitoring."""
    p, pm = get_pair(db, a, pid)
    missing = monitor_missing(db, p, pm, approval_map(db, [pid]).get(pid, {}))
    if missing:
        raise HTTPException(409, "This project is not yet released for monitoring. Project MM must enter: " + ", ".join(missing))
    return p, pm


def serialize(a: Access, p: Project, pm: PmProject, ctx) -> dict:
    today = a.today
    start, finish = p.start_date, p.planned_completion_date
    expected = pm.expected_finish or finish
    stage, route, dropped = pm.stage, pm.route, pm.dropped
    values = ctx["approvals"].get(p.id, {})
    registered = cost_cr(p)
    eff, src = gross_cost_cr(p, values)
    threshold = float(ctx["settings"].amr_threshold)
    cat = project_amr_category(p, pm, values, threshold)
    status, delay_days = R.delay_status(stage, dropped, start, finish, expected, today)
    plan = ctx["plans"].get(p.id)
    if plan and stage >= R.ONGOING:
        progress, planned, psrc = plan["actual"], plan["planned"], f"S-Curve: {plan['plan_name']} (FY {ctx['fy']})"
    else:
        progress = float(pm.progress or 0)
        planned = round(R.planned_pct(start, finish, today), 1) if stage >= R.ONGOING else 0.0
        psrc = "Manual update"
    act = None if dropped else R.NEXT_ACTIONS.get(stage)
    next_action = None
    if act:
        allowed, reason = can_advance(a, pm)
        blocked = act["needs100"] and progress < 100
        pending = len(missing(ctx["steps"], stage, route, values)) if R.FORMULATION <= stage <= R.STAGE2 else 0
        if allowed and blocked:
            reason = "Physical progress must reach 100%"
        elif allowed and pending:
            reason = f"{pending} approval process(es) pending for this stage"
        next_action = {"label": act["label"], "approval": act["approval"], "needs100": act["needs100"],
                       "allowed": allowed and not blocked and not pending, "pending": pending, "reason": reason}
    sb_window = R.STAGE_WINDOW.get(stage)
    can_send_back = bool(not dropped and stage in R.SEND_BACK_STAGES and sb_window and a.has(R.code(sb_window, "approve")))
    apl = [s for s in ctx["steps"].get(stage, []) if route_on(s, route)]
    gate = gate_values(p, values)
    missing_gate = [] if pm.admin_released else gate_missing(p, values, pm, threshold)
    return {
        "id": p.id, "code": pm.business_no, "name": p.name,
        "prNo": pm.pr_no, "poNo": pm.po_no, "displayNo": display_no(p, pm), "contractSigned": contract_signed(p),
        "stage2Date": iso(gate["stage2_date"]), "stage2Cost": gate["stage2_cost"], "loaDate": iso(p.loa_date),
        "atNo": pm.po_no or pm.linked_at_no or "", "executingAgency": p.contractor or "",
        "implementationPeriod": p.schedule_count, "implementationUnit": p.schedule_unit,
        "effectiveDate": iso(p.start_date), "monitorable": not dropped and not missing_gate, "monitorMissing": missing_gate,
        "grossCost": round(eff, 4), "monitorSelected": bool(pm.monitor_selected), "selectedBy": pm.selected_by, "selectedAt": iso(pm.selected_at),
        "needsSelection": eff < threshold,
        "adminReleased": bool(pm.admin_released), "releasedBy": pm.released_by, "releasedAt": iso(pm.released_at), "releaseNote": pm.release_note,
        "canPlan": a.plans(p.id),
        "dept": ctx["depts"].get(p.department_id) or pm.dept_name or "", "departmentId": p.department_id,
        "cost": round(registered, 4), "effectiveCost": round(eff, 4), "costSource": src,
        "start": iso(start), "finish": iso(finish), "expectedFinish": iso(expected),
        "delayDays": delay_days, "delayReason": pm.delay_reason or "",
        "stage": stage, "stageName": R.STAGES[stage], "dropped": dropped,
        "route": route, "routeName": R.ROUTES.get(route, route),
        "pm": p.manager_id, "pmName": ctx["names"].get(p.manager_id, "—"), "description": p.description or "",
        "progress": round(progress, 2), "planned": planned, "progressSource": psrc, "hasActivePlan": bool(plan),
        "status": status, "category": cat, "fyClass": R.fy_classification(start, today),
        "parentId": pm.parent_id, "parentCode": ctx["codes"].get(pm.parent_id), "children": ctx["children"].get(p.id, 0),
        "registeredOn": iso(pm.registered_on), "canRecordCompletion": stage == R.ONGOING and not dropped and can_advance(a, pm)[0], "completedOn": iso(p.actual_completion_date or pm.completed_on), "commissionedOn": iso(pm.commissioned_on),
        "approvalProgress": {"done": sum(1 for s in apl if R.step_done(s, values.get(s.key))), "total": len(apl)},
        "nextAction": next_action,
        "canEdit": not dropped and a.can_on(p.id, "projects", "edit"),
        "canSendBack": can_send_back,
        "sendBackTargets": [{"stage": i, "name": R.STAGES[i]} for i in range(R.FORMULATION, stage)] if can_send_back else [],
        "canDrop": not dropped and stage < R.COMPLETED and a.can_on(p.id, "projects", "edit"),
        "canUpdateProgress": stage == R.ONGOING and not dropped and a.can_on(p.id, "ongoing", "edit"),
        "planMonthly": plan["monthly"] if plan else None,        "editableApprovalStages": editable_stages(a, pm),
        "lastAction": iso(ctx["last"].get(p.id)),
        "version": p.version,
    }


def pairs_for(db, a: Access, ids=None):
    org = a.user.organization_id
    materialize(db, org, a.today)
    q = (select(Project, PmProject).join(PmProject, PmProject.project_id == Project.id)
         .where(Project.organization_id == org, Project.is_active.is_(True)))
    if ids is not None:
        q = q.where(Project.id.in_(ids))
    rows = db.execute(q.order_by(PmProject.registered_on, PmProject.project_no)).all()
    return [(p, m) for p, m in rows if a.manages(p.id)]


def get_pair(db, a: Access, pid):
    rows = pairs_for(db, a, [pid])
    if not rows:
        raise HTTPException(404, "Project not found")
    return rows[0]


def add_history(db, a: Access, pid, from_stage, to_stage, action, remark=""):
    db.add(PmHistory(organization_id=a.user.organization_id, project_id=pid, on_date=a.today, from_stage=from_stage,
                     to_stage=to_stage, action=action, by_name=a.name, remark=remark))


def approval_stages(db, org_id, pm: PmProject, values: dict, editable) -> list[dict]:
    """Stage-wise approval processes with their values (Stage Management and Approval & Contract Data)."""
    all_steps = steps_by_stage(db, org_id, include_inactive=True)
    out = []
    for st in (R.FORMULATION, R.STAGE1, R.TENDERING, R.STAGE2):
        steps = []
        for s in all_steps[st]:
            v = values.get(s.key)
            if not s.active and not v:
                continue  # removed processes stay visible only where they hold data
            steps.append({"key": s.key, "no": s.no, "name": s.name, "dataField": s.data_field,
                          "plant": s.plant, "corporate": s.corporate, "board": s.board, "active": s.active,
                          "applicable": route_on(s, pm.route) and s.active,
                          "value": {"date": iso(v.on_date), "gross": float(v.gross) if v.gross is not None else None,
                                    "net_itc": float(v.net_itc) if v.net_itc is not None else None, "remark": v.remark,
                                    "updated_by": v.updated_by, "updated_at": v.updated_at.isoformat() if v.updated_at else None} if v else None,
                          "done": R.step_done(s, v)})
        out.append({"key": R.STAGE_TO_KEY[st], "stage": st, "label": R.STAGE_LABEL[R.STAGE_TO_KEY[st]],
                    "window": R.STAGE_WINDOW[st], "editable": st in editable, "steps": steps})
    return out


def write_approval_values(db, pid: str, steps: dict, items, today, by_name: str, allowed=None) -> int:
    """Save approval-process values (shared by Stage Management and Project MM → Approval & Contract Data)."""
    changed = 0
    for v in items:
        s = steps.get(v.key)
        if not s:
            raise HTTPException(422, f"Unknown approval process: {v.key}")
        stage = R.STAGE_KEY_TO_STAGE[s.stage_key]
        if allowed is not None and stage not in allowed:
            raise HTTPException(403, f"You cannot edit '{s.name}' ({R.STAGES[stage]}) at this point")
        if v.on and v.on > today:
            raise HTTPException(422, f"'{s.name}' date cannot be in the future")
        row = db.get(PmApprovalValue, (pid, v.key))
        if v.key == "stage2_cost":  # Project MM final freeze: changed only through an approved revision
            from app.api.v1.mm_chain import guard_frozen, stage_amount
            new_rs = (Decimal(str(v.gross)) * CRORE).quantize(Decimal("0.01")) if v.gross else None
            if new_rs != (stage_amount(row) if row else None):
                guard_frozen(db, pid, new_rs)
        if not v.on and v.gross is None and v.net_itc is None and not v.remark.strip():
            if row and row.target_date is None:
                db.delete(row)
                changed += 1
            elif row and (row.on_date or row.gross is not None or row.remark):
                row.on_date, row.gross, row.net_itc, row.amount_rs, row.remark = None, None, None, None, ""
                row.updated_by = by_name
                changed += 1
            continue
        new = (v.on, Decimal(str(v.gross)) if v.gross is not None else None,
               Decimal(str(v.net_itc)) if v.net_itc is not None else None, v.remark.strip())
        if row and (row.on_date, row.gross, row.net_itc, row.remark or "") == new:
            continue
        if not row:
            row = PmApprovalValue(project_id=pid, step_key=v.key)
            db.add(row)
        if row.gross != new[1]:  # amount entered here in ₹ crore: keep the ₹ figure (Project MM) in step
            row.amount_rs = (new[1] * CRORE).quantize(Decimal("0.01")) if new[1] is not None else None
        row.on_date, row.gross, row.net_itc, row.remark = new
        row.updated_by = by_name
        changed += 1
    db.flush()
    if changed:
        from app.api.v1.mm_chain import freeze_if_due
        freeze_if_due(db, pid, by_name)
    return changed


def detail(db, a: Access, pid) -> dict:
    p, pm = get_pair(db, a, pid)
    ctx = build_ctx(db, a, [(p, pm)])
    out = serialize(a, p, pm, ctx)
    values = ctx["approvals"].get(pid, {})
    out["approvalStages"] = approval_stages(db, a.user.organization_id, pm, values, out["editableApprovalStages"])
    out["history"] = [{"date": iso(h.on_date), "from_stage": h.from_stage, "to_stage": h.to_stage, "action": h.action,
                       "by_name": h.by_name, "remark": h.remark}
                      for h in db.scalars(select(PmHistory).where(PmHistory.project_id == pid).order_by(PmHistory.on_date, PmHistory.created_at))]
    out["progressLog"] = [{"date": iso(r.on_date), "pct": float(r.pct)} for r in db.scalars(
        select(PmProgressLog).where(PmProgressLog.project_id == pid).order_by(PmProgressLog.on_date))]
    out["childList"] = [{"id": c.project_id, "code": c.business_no, "name": n, "stage": R.STAGES[c.stage]}
                        for c, n in db.execute(select(PmProject, Project.name).join(Project, Project.id == PmProject.project_id)
                                               .where(PmProject.parent_id == pid).order_by(PmProject.project_no)).all()]
    return out


def sync_project(db, p: Project, pm: PmProject, today):
    """Keep the shared Project List phase / completion in step with the monitoring stage."""
    p.lifecycle_status = R.lifecycle_status(pm.stage)
    org = p.organization_id
    if pm.stage >= R.COMPLETED and not pm.dropped:
        p.actual_completion_date = p.actual_completion_date or today
        closed = db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id == org, ProjectStatus.is_active.is_(True),
                                                       ProjectStatus.is_closed.is_(True), ProjectStatus.code == "COMPLETED")) \
            or db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id == org, ProjectStatus.is_active.is_(True),
                                                     ProjectStatus.is_closed.is_(True)))
        if closed:
            p.status_id = closed.id


# ------------------------------------------------------------------ session & lookups
@router.get("/me")
def me(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    st = settings_of(db, a.user.organization_id)
    return ok({"permissions": sorted(a.codes), "admin": a.admin, "allProjects": a.all_projects,
               "settings": {"amr_threshold": float(st.amr_threshold), "id_prefix": st.id_prefix},
               "stages": R.STAGES, "routes": R.ROUTES, "today": iso(a.today), "fy": R.fy_short(a.today)})


@router.get("/lookups")
def lookups(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    org = a.user.organization_id
    depts = department_choices(db, org)
    emps = [{"id": e.id, "name": e.full_name or e.employee_number, "number": e.employee_number}
            for e in db.scalars(select(Employee).where(Employee.organization_id == org, Employee.deleted_at.is_(None),
                                                       Employee.status.in_(("Active", "Transferred"))).order_by(Employee.full_name))]
    return ok({"departments": depts, "employees": emps, "ownEmployee": a.employee_id})


# ------------------------------------------------------------------ registration
class ProjectIn(Input):
    # Department, cost and schedule may follow later for projects Admin added as Ongoing (2026-11-19);
    # registration still asks for all of them.
    name: str = Field(min_length=3, max_length=120)
    department_id: str | None = None
    cost: float | None = Field(default=None, gt=0, lt=1_000_000)  # ₹ crore
    start: date | None = None
    finish: date | None = None
    pm: str | None = None  # employee id
    route: str | None = None
    expected_finish: date | None = None
    parent_id: str | None = None
    description: str = ""
    delay_reason: str = ""
    version: int | None = None

    @field_validator("finish")
    @classmethod
    def finish_after_start(cls, v, info):
        if v and info.data.get("start") and v <= info.data["start"]:
            raise ValueError("Scheduled completion must be after the start date")
        return v

    @field_validator("route")
    @classmethod
    def valid_route(cls, v):
        if v and v not in R.ROUTES:
            raise ValueError(f"Route must be one of: {', '.join(R.ROUTES)}")
        return v or None


def department(db, org, key):
    node = db.get(OrganizationNode, key)
    if not node or node.organization_id != org or node.kind != "department" or not node.is_active:
        raise HTTPException(422, "Choose an active department")
    return node


def manager(db, a: Access, requested: str | None, current: str | None = None) -> str:
    chosen = requested if a.admin and requested else (current or a.employee_id)
    if not chosen:
        raise HTTPException(422, "Choose the project manager" if a.admin else "Your login is not linked to an employee")
    e = db.get(Employee, chosen)
    if not e or e.organization_id != a.user.organization_id or e.deleted_at or e.status not in ("Active", "Transferred"):
        raise HTTPException(422, "The project manager must be an active employee")
    return chosen


def check_parent(db, a: Access, pid, parent_id):
    if not parent_id:
        return None
    if parent_id == pid:
        raise HTTPException(422, "A project cannot be its own parent")
    get_pair(db, a, parent_id)
    cur = parent_id
    while cur:
        row = db.get(PmProject, cur)
        cur = row.parent_id if row else None
        if pid is not None and cur == pid:
            raise HTTPException(422, "That parent would create a cycle of child projects")
    return parent_id


@router.get("/projects")
def list_projects(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    pairs = pairs_for(db, a)
    ctx = build_ctx(db, a, pairs)
    return ok([serialize(a, p, m, ctx) for p, m in pairs])


@router.get("/projects/{pid}")
def project_detail(pid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    return ok(detail(db, a, pid))


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("projects", "create")
    if not (body.department_id and body.cost and body.start and body.finish):
        raise HTTPException(422, "Registration needs the department, estimated cost, start and scheduled completion")
    org = a.user.organization_id
    performance.lock(db, a.user)
    st = settings_of(db, org)
    dept = department(db, org, body.department_id)
    plant_level = R.category(body.cost, float(st.amr_threshold)) == "Plant Level AMR"
    pm_id = manager(db, a, body.pm) if body.pm or not plant_level else None
    parent = check_parent(db, a, None, body.parent_id)
    status = db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id == org, ProjectStatus.is_active.is_(True),
                                                   ProjectStatus.is_closed.is_(False)).order_by(ProjectStatus.code.desc()))
    if not status:
        raise HTTPException(422, "An active project status must be configured")
    route = body.route or R.default_route(body.cost, float(st.amr_threshold))
    project = Project(organization_id=org, code="PRJ_" + uuid.uuid4().hex[:16], name=body.name.strip(),
                      status_id=status.id, plant_id=dept.parent_id, department_id=dept.id, manager_id=pm_id,
                      start_date=body.start, planned_completion_date=body.finish,
                      project_value=(Decimal(str(body.cost)) * CRORE).quantize(Decimal("0.01")),
                      description=body.description.strip() or None, lifecycle_status="Formulation",
                      created_by=a.user.id, updated_by=a.user.id)
    db.add(project)
    db.flush()
    pm = PmProject(project_id=project.id, organization_id=org, project_no=next_no(db, org, st.id_prefix, a.today),
                   stage=R.REGISTRATION, route=route, dropped=False, parent_id=parent, delay_reason="",
                   progress=Decimal(0), registered_on=a.today)
    db.add(pm)
    db.flush()
    seed_project_capex(db, project.id, body.cost, body.start, body.finish)  # phased BE = RE per FY
    add_history(db, a, project.id, "", R.STAGES[R.REGISTRATION], "Project registered")
    record(db, request, a.user, "monitoring.project_registered", project,
           new={"project_no": pm.project_no, "name": project.name, "cost_cr": body.cost, "route": R.ROUTES[route]})
    from app.services import project_kpa  # selected-project KPAs may already apply
    project_kpa.safe_sync(db, request, a.user, {project.id})
    return ok(detail(db, a, project.id), "Project registered")


class ProjectEditIn(ProjectIn):
    actual_completion_date: date | None = None
    at_no: str | None = Field(default=None, max_length=60)
    at_date: date | None = None
    executing_agency: str | None = Field(default=None, max_length=160)
    implementation_period: int | None = Field(default=None, ge=1, le=1200)
    implementation_unit: str | None = None

    @field_validator("implementation_unit")
    @classmethod
    def valid_implementation_unit(cls, value):
        if value and value not in ("Month", "Week"):
            raise ValueError("Implementation unit must be Month or Week")
        return value



def record_completion_date(db, a, p, pm, completed):
    if completed > a.today or (p.start_date and completed < p.start_date):
        raise HTTPException(422, "Completion must be between the contract start and today")
    require_completion_certificate(db, a.user, p, pm)
    p.actual_completion_date = pm.completed_on = completed
    pm.stage = max(pm.stage, R.COMPLETED)
    pm.progress = Decimal(100)
    sync_project(db, p, pm, completed)


def require_delay_reason(scheduled, expected, reason):
    from app.services.delay_reason import plain_delay_reason
    if scheduled and expected and expected > scheduled and not plain_delay_reason(reason):
        raise HTTPException(422, "Enter a reason for delay when expected completion is after scheduled completion")


@router.put("/projects/{pid}")
def update_project(pid: str, body: ProjectEditIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, pm = get_pair(db, a, pid)
    a.need_on(pid, "projects", "edit")
    if pm.dropped:
        raise HTTPException(400, "A dropped project cannot be edited")
    if body.version is not None and body.version != p.version:
        raise HTTPException(409, "This record changed. Refresh before editing")
    require_delay_reason(body.finish or p.planned_completion_date,
                         body.expected_finish or pm.expected_finish or body.finish or p.planned_completion_date,
                         body.delay_reason)
    if body.department_id or not p.department_id:
        if body.department_id:
            dept = department(db, a.user.organization_id, body.department_id)
            p.department_id, p.plant_id = dept.id, dept.parent_id
    pm.parent_id = check_parent(db, a, pid, body.parent_id)
    p.name = body.name.strip()
    if body.cost is not None:  # details not yet available stay as they are
        p.project_value = (Decimal(str(body.cost)) * CRORE).quantize(Decimal("0.01"))
    if body.start is not None or body.finish is not None:
        start, finish = body.start or p.start_date, body.finish or p.planned_completion_date
        if start and finish and finish <= start:
            raise HTTPException(422, "Scheduled completion must be after the start date")
        p.start_date, p.planned_completion_date = start, finish
    p.description = body.description.strip() or None
    p.updated_by = a.user.id
    pm.route = body.route or pm.route
    threshold = float(settings_of(db, a.user.organization_id).amr_threshold)
    plant_level = project_amr_category(p, pm, approval_map(db, [pid]).get(pid, {}), threshold) == "Plant Level AMR"
    plant_fields = {"at_no", "at_date", "executing_agency", "implementation_period", "implementation_unit"} & body.model_fields_set
    if plant_fields and not plant_level:
        raise HTTPException(422, "These fields are available for Plant Level AMR projects")
    if plant_level:
        duplicate_name = db.scalar(select(Project.id).where(Project.organization_id == a.user.organization_id,
            Project.is_active.is_(True), Project.id != pid, func.lower(func.trim(Project.name)) == p.name.lower()).limit(1))
        if duplicate_name:
            raise HTTPException(409, "A project with this name already exists.")
    if plant_fields:
        if "at_no" in plant_fields:
            at_no = (body.at_no or "").strip()
            if at_no:
                from app.models import MmAtRecord
                duplicate_po = db.scalar(select(PmProject.project_id).join(Project, Project.id == PmProject.project_id).where(
                    PmProject.organization_id == a.user.organization_id, Project.is_active.is_(True), Project.id != pid,
                    func.lower(func.trim(PmProject.po_no)) == at_no.lower()).limit(1))
                duplicate_at = db.scalar(select(MmAtRecord.id).join(Project, Project.id == MmAtRecord.project_id).where(
                    MmAtRecord.organization_id == a.user.organization_id, Project.is_active.is_(True), Project.id != pid,
                    func.lower(func.trim(MmAtRecord.at_no)) == at_no.lower()).limit(1))
                if duplicate_po or duplicate_at:
                    raise HTTPException(409, "A project with this A/T number already exists.")
            pm.po_no = at_no or None
        if "at_date" in plant_fields:
            p.loa_date = body.at_date
        if "executing_agency" in plant_fields:
            from app.models import PmPlantAmr
            agency = (body.executing_agency or "").strip()
            p.contractor = agency or None
            plant_master = db.get(PmPlantAmr, pid)
            if plant_master:
                plant_master.executing_agency = agency
        if "implementation_period" in plant_fields:
            p.schedule_count = body.implementation_period
        if "implementation_unit" in plant_fields:
            p.schedule_unit = body.implementation_unit
    if body.pm or p.manager_id or not plant_level:
        p.manager_id = manager(db, a, body.pm, p.manager_id)
    if body.expected_finish:
        pm.expected_finish = body.expected_finish
    elif pm.expected_finish is None:
        pm.expected_finish = p.planned_completion_date
    pm.delay_reason = body.delay_reason.strip()
    if body.actual_completion_date is not None:
        if pm.stage != R.ONGOING:
            raise HTTPException(422, "Only ongoing projects can be marked completed here")
        allowed, reason = can_advance(a, pm)
        if not allowed:
            raise HTTPException(403, reason)
        record_completion_date(db, a, p, pm, body.actual_completion_date)
        add_history(db, a, pid, R.STAGES[R.ONGOING], R.STAGES[R.COMPLETED],
                    "Project completed", f"Actual completion date: {body.actual_completion_date}")
    db.flush()
    seed_project_capex(db, pid, cost_cr(p), p.start_date, p.planned_completion_date)  # adds FYs the new schedule covers
    record(db, request, a.user, "monitoring.project_updated", p, new={"project_no": pm.project_no, "name": p.name})
    from app.services import project_kpa  # Project Manager KPAs follow the project's manager
    project_kpa.safe_sync(db, request, a.user, {pid})
    return ok(detail(db, a, pid), "Project updated")


# ------------------------------------------------------------------ stage windows
class ApprovalValueIn(Input):
    key: str
    on: date | None = None
    gross: float | None = Field(default=None, ge=0)
    net_itc: float | None = Field(default=None, ge=0)
    remark: str = Field(default="", max_length=1000)


class ApprovalIn(Input):
    values: list[ApprovalValueIn]


class RemarkIn(Input):
    remark: str = Field(default="", max_length=2000)


class SendBackIn(Input):
    remark: str = Field(default="", max_length=2000)
    to_stage: int = Field(ge=R.FORMULATION, le=R.TENDERING)


class ProgressIn(Input):
    pct: float = Field(ge=0, le=100)
    on: date
    expected_finish: date | None = None
    delay_reason: str | None = None


@router.put("/projects/{pid}/approvals")
def save_approvals(pid: str, body: ApprovalIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Save approval-process values. Saving never clears a stage."""
    p, pm = get_pair(db, a, pid)
    allowed = set(editable_stages(a, pm))
    if not allowed:
        raise HTTPException(403, "You cannot record approval processes for this project")
    steps = {s.key: s for st in steps_by_stage(db, a.user.organization_id, True).values() for s in st}
    changed = write_approval_values(db, pid, steps, body.values, a.today, a.name, allowed)
    record(db, request, a.user, "monitoring.approvals_saved", p, new={"project_no": pm.project_no, "fields": changed})
    return ok(detail(db, a, pid), "Approval processes saved")


@router.post("/projects/{pid}/advance")
def advance(pid: str, body: RemarkIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, pm = get_pair(db, a, pid)
    if pm.dropped:
        raise HTTPException(400, "This project has been dropped")
    stage = pm.stage
    act = R.NEXT_ACTIONS.get(stage)
    if not act:
        raise HTTPException(400, "No further workflow action for this project")
    allowed, reason = can_advance(a, pm)
    if not allowed:
        raise HTTPException(403, reason)
    if act["needs100"]:
        plan = project_progress(db, R.fy_short(a.today), [pid], a.today).get(pid)
        value = plan["actual"] if plan else float(pm.progress or 0)
        if value < 100:
            raise HTTPException(400, f"Physical progress must reach 100% before completion (now {value:.1f}%)")
    if R.FORMULATION <= stage <= R.STAGE2:
        pending = missing(steps_by_stage(db, a.user.organization_id), stage, pm.route, approval_map(db, [pid]).get(pid, {}))
        if pending:
            listed = "; ".join(f"{s.no} – {s.name}" for s in pending[:6])
            more = f" and {len(pending) - 6} more" if len(pending) > 6 else ""
            raise HTTPException(400, f"Cannot clear {R.STAGES[stage]}. Pending: {listed}{more}")
    if stage == R.ONGOING:
        require_completion_certificate(db, a.user, p, pm)
    new_stage = stage + 1
    pm.stage = new_stage
    if new_stage == R.ONGOING and not db.scalar(select(PmProgressLog.id).where(PmProgressLog.project_id == pid).limit(1)):
        db.add(PmProgressLog(project_id=pid, on_date=a.today, pct=Decimal(0)))
    elif new_stage == R.COMPLETED:
        pm.completed_on, pm.progress = a.today, Decimal(100)
    elif new_stage == R.COMMISSIONED:
        pm.commissioned_on = a.today
    sync_project(db, p, pm, a.today)
    add_history(db, a, pid, R.STAGES[stage], R.STAGES[new_stage], act["done"], body.remark.strip())
    db.flush()
    record(db, request, a.user, "monitoring.stage_advanced", p,
           old={"stage": R.STAGES[stage]}, new={"stage": R.STAGES[new_stage], "remark": body.remark.strip()})
    return ok(detail(db, a, pid), act["done"])


@router.post("/projects/{pid}/send-back")
def send_back(pid: str, body: SendBackIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Send back to any earlier stage; remark mandatory; data and history retained."""
    p, pm = get_pair(db, a, pid)
    if pm.dropped or pm.stage not in R.SEND_BACK_STAGES:
        raise HTTPException(400, "Only projects at Stage-1, Tendering or Stage-2 can be sent back")
    a.need(R.STAGE_WINDOW[pm.stage], "approve")
    if body.to_stage >= pm.stage:
        raise HTTPException(422, "Send back must target an earlier stage")
    if not body.remark.strip():
        raise HTTPException(422, "A remark is required to send back")
    old = pm.stage
    pm.stage = body.to_stage
    sync_project(db, p, pm, a.today)
    add_history(db, a, pid, R.STAGES[old], R.STAGES[body.to_stage],
                f"Sent back from {R.STAGES[old]} to {R.STAGES[body.to_stage]}", body.remark.strip())
    db.flush()
    record(db, request, a.user, "monitoring.sent_back", p, old={"stage": R.STAGES[old]},
           new={"stage": R.STAGES[body.to_stage], "remark": body.remark.strip()})
    return ok(detail(db, a, pid), "Sent back")


@router.post("/projects/{pid}/drop")
def drop_project(pid: str, body: RemarkIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, pm = get_pair(db, a, pid)
    a.need_on(pid, "projects", "edit")
    if pm.dropped or pm.stage >= R.COMPLETED:
        raise HTTPException(400, "This project cannot be dropped")
    if not body.remark.strip():
        raise HTTPException(422, "A reason is required to drop a project")
    pm.dropped = True
    add_history(db, a, pid, R.STAGES[pm.stage], R.STAGES[pm.stage], "Project dropped", body.remark.strip())
    db.flush()
    record(db, request, a.user, "monitoring.project_dropped", p, new={"remark": body.remark.strip()})
    return ok(detail(db, a, pid), "Project dropped")


@router.post("/projects/{pid}/progress")
def update_progress(pid: str, body: ProgressIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, pm = get_pair(db, a, pid)
    a.need_on(pid, "ongoing", "edit")
    if pm.stage != R.ONGOING or pm.dropped:
        raise HTTPException(400, "Progress can be updated only for ongoing projects")
    if body.on > a.today:
        raise HTTPException(422, "Progress date cannot be in the future")
    reason = pm.delay_reason if body.delay_reason is None else body.delay_reason.strip()
    require_delay_reason(p.planned_completion_date, body.expected_finish or pm.expected_finish, reason)
    if body.delay_reason is not None:
        pm.delay_reason = reason
    if project_progress(db, R.fy_short(a.today), [pid], a.today).get(pid):
        if body.expected_finish:
            pm.expected_finish = body.expected_finish
            db.flush()
            record(db, request, a.user, "monitoring.expected_finish_updated", p, new={"expected_finish": body.expected_finish})
            return ok(detail(db, a, pid), "Expected completion updated")
        raise HTTPException(400, "This project has an active S-Curve plan – progress is derived from Daily Progress actuals")
    pm.progress = Decimal(str(round(body.pct, 1)))
    if body.expected_finish:
        pm.expected_finish = body.expected_finish
    db.add(PmProgressLog(project_id=pid, on_date=body.on, pct=pm.progress))
    db.flush()
    record(db, request, a.user, "monitoring.progress_updated", p, new={"pct": body.pct, "on": body.on})
    return ok(detail(db, a, pid), "Progress updated")


# ------------------------------------------------------------------ admin: settings
class SettingsIn(Input):
    amr_threshold: float = Field(ge=0, le=50)
    id_prefix: str = Field(min_length=1, max_length=20)
    lock_backdated: bool = True
    appendix_lock_after_publish: bool = True
    dpr_backdate_days: int = Field(default=3, ge=0, le=365)
    lock_be: bool = False
    lock_re: bool = False
    plant_contracts_enabled: bool = False
    plant_dpr_enabled: bool = False
    plant_scurve_enabled: bool = False
    tv_activity_seconds: int | None = Field(default=None, ge=1, le=300)
    notesheet_retention_days: int = Field(default=30, ge=1, le=3650)
    fy_open: list[str] = Field(default_factory=list, max_length=10)


def open_fys(st: PmSettings, today) -> list[str]:
    """FYs open for data entry (S-Curve plans, DPR); default previous, current and next FY."""
    if st.fy_open:
        return list(st.fy_open)
    cur = R.fy_short(today)
    return [R.prev_fy(cur), cur, R.next_fy(cur)]


def fy_open_check(db, a: "Access", fy: str):
    if a.admin:
        return
    if fy not in open_fys(settings_of(db, a.user.organization_id), a.today):
        raise HTTPException(403, f"FY {fy} is closed for data entry")


def settings_json(st: PmSettings, today=None) -> dict:
    from datetime import date as _d
    return {"amr_threshold": float(st.amr_threshold), "id_prefix": st.id_prefix,
            "lock_backdated": bool(st.lock_backdated), "appendix_lock_after_publish": bool(st.appendix_lock_after_publish),
            "dpr_backdate_days": int(st.dpr_backdate_days if st.dpr_backdate_days is not None else 3),
            "fy_open": open_fys(st, today or _d.today()),
            "lock_be": bool(st.lock_be), "lock_re": bool(st.lock_re),
            "plant_contracts_enabled": bool(st.plant_contracts_enabled), "plant_dpr_enabled": bool(st.plant_dpr_enabled), "plant_scurve_enabled": bool(st.plant_scurve_enabled),
            "tv_activity_seconds": int(st.tv_activity_seconds or 5),
            "notesheet_retention_days": int(st.notesheet_retention_days or 30)}


@router.get("/settings")
def get_settings(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    return ok(settings_json(settings_of(db, a.user.organization_id)))


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "edit")
    if not re.fullmatch(r"[A-Za-z0-9-]+", body.id_prefix):
        raise HTTPException(422, "The Project ID prefix may contain letters, digits and '-' only")
    st = settings_of(db, a.user.organization_id)
    old = settings_json(st)
    st.amr_threshold, st.id_prefix = Decimal(str(body.amr_threshold)), body.id_prefix
    st.lock_backdated, st.appendix_lock_after_publish = body.lock_backdated, body.appendix_lock_after_publish
    if any(not re.fullmatch(r"\d{4}-\d{2}", f) for f in body.fy_open):
        raise HTTPException(422, "Financial years must look like 2026-27")
    st.dpr_backdate_days, st.fy_open = body.dpr_backdate_days, sorted(set(body.fy_open)) or None
    st.lock_be, st.lock_re = body.lock_be, body.lock_re
    st.plant_contracts_enabled, st.plant_dpr_enabled, st.plant_scurve_enabled = body.plant_contracts_enabled, body.plant_dpr_enabled, body.plant_scurve_enabled
    if body.tv_activity_seconds is not None:
        st.tv_activity_seconds = body.tv_activity_seconds
    st.notesheet_retention_days = body.notesheet_retention_days
    db.flush()
    record(db, request, a.user, "monitoring.settings_saved", db.get(Organization, a.user.organization_id), old=old, new=body.model_dump())
    return ok(settings_json(st), "Settings saved")


# ------------------------------------------------------------------ admin: workflow administration
def step_json(s: PmWorkflowStep) -> dict:
    return {"id": s.id, "key": s.key, "stage_key": s.stage_key, "no": s.no, "name": s.name, "plant": s.plant,
            "corporate": s.corporate, "board": s.board, "data_field": s.data_field, "active": s.active,
            "sort": s.sort, "system": s.system}


@router.get("/workflow")
def workflow(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    steps = steps_by_stage(db, a.user.organization_id, include_inactive=True)
    return ok([{"key": k, "label": R.STAGE_LABEL[k], "steps": [step_json(s) for s in steps[st]]}
               for k, st, _ in R.APPROVAL_STAGE_DEFS])


class StepIn(Input):
    stage_key: str
    no: str = Field(min_length=1, max_length=10)
    name: str = Field(min_length=2, max_length=200)
    plant: bool = True
    corporate: bool = True
    board: bool = True
    data_field: str = "Date"


def own_step(db, a: Access, sid) -> PmWorkflowStep:
    s = db.get(PmWorkflowStep, sid)
    if not s or s.organization_id != a.user.organization_id:
        raise HTTPException(404, "Approval process not found")
    return s


def check_step(body: StepIn):
    if body.stage_key not in R.STAGE_KEY_TO_STAGE:
        raise HTTPException(422, "Unknown stage")
    if body.data_field not in ("Date", "Amount"):
        raise HTTPException(422, "Data field must be Date or Amount")
    if not (body.plant or body.corporate or body.board):
        raise HTTPException(422, "Choose at least one route")


@router.post("/workflow")
def add_step(body: StepIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "edit")
    check_step(body)
    org = a.user.organization_id
    ensure_steps(db, org)
    last = db.scalar(select(func.max(PmWorkflowStep.sort)).where(PmWorkflowStep.organization_id == org,
                                                                  PmWorkflowStep.stage_key == body.stage_key)) or 0
    s = PmWorkflowStep(organization_id=org, key="custom_" + uuid.uuid4().hex[:10], stage_key=body.stage_key, no=body.no,
                       name=body.name, plant=body.plant, corporate=body.corporate, board=body.board,
                       data_field=body.data_field, active=True, sort=last + 5, system=False)
    db.add(s)
    db.flush()
    record(db, request, a.user, "monitoring.process_added", s, new=step_json(s))
    return ok(step_json(s), "Approval process added")


@router.put("/workflow/{sid}")
def edit_step(sid: str, body: StepIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "edit")
    check_step(body)
    s = own_step(db, a, sid)
    old = step_json(s)
    if s.system and (body.data_field != s.data_field or body.stage_key != s.stage_key):
        raise HTTPException(422, "The stage and data field of a system process cannot change")
    if s.stage_key != body.stage_key:
        last = db.scalar(select(func.max(PmWorkflowStep.sort)).where(PmWorkflowStep.organization_id == s.organization_id,
                                                                      PmWorkflowStep.stage_key == body.stage_key)) or 0
        s.sort = last + 5
    s.stage_key, s.no, s.name = body.stage_key, body.no, body.name
    s.plant, s.corporate, s.board, s.data_field = body.plant, body.corporate, body.board, body.data_field
    db.flush()
    record(db, request, a.user, "monitoring.process_changed", s, old=old, new=step_json(s))
    return ok(step_json(s), "Approval process saved")


class MoveIn(Input):
    direction: str


@router.post("/workflow/{sid}/move")
def move_step(sid: str, body: MoveIn, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "edit")
    s = own_step(db, a, sid)
    same = list(db.scalars(select(PmWorkflowStep).where(PmWorkflowStep.organization_id == s.organization_id,
                                                         PmWorkflowStep.stage_key == s.stage_key).order_by(PmWorkflowStep.sort, PmWorkflowStep.no)))
    i = same.index(s)
    j = i - 1 if body.direction == "up" else i + 1
    if 0 <= j < len(same):
        same[i], same[j] = same[j], same[i]
        for n, row in enumerate(same):
            row.sort = (n + 1) * 10
    db.flush()
    return ok(None, "Order saved")


@router.delete("/workflow/{sid}")
def remove_step(sid: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "edit")
    s = own_step(db, a, sid)
    if s.system:
        raise HTTPException(422, "Cost and approval processes used by the rules cannot be removed")
    s.active = False
    db.flush()
    record(db, request, a.user, "monitoring.process_removed", s, old=step_json(s))
    return ok(step_json(s), "Approval process removed. Projects that hold data for it still show it")


@router.post("/workflow/{sid}/restore")
def restore_step(sid: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "edit")
    s = own_step(db, a, sid)
    s.active = True
    db.flush()
    record(db, request, a.user, "monitoring.process_restored", s, new=step_json(s))
    return ok(step_json(s), "Approval process restored")


# ------------------------------------------------------------------ admin: roles & permissions
@router.get("/permissions")
def permissions(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "view")
    roles = []
    for r in db.scalars(select(Role).where(Role.organization_id == a.user.organization_id).order_by(Role.name)):
        roles.append({"id": r.id, "name": r.name,
                      "codes": sorted(p.permission.code for p in r.permissions if p.permission.code.startswith("pm."))})
    return ok({"sections": [{"key": k, "label": l, "windows": [{"key": w, "label": wl} for w, wl in ws]} for k, l, ws in R.SECTIONS],
               "actions": R.ACTIONS, "allProjects": R.ALL_PROJECTS, "roles": roles, "templates": R.ROLE_TEMPLATES})


class RoleCodesIn(Input):
    codes: list[str]


@router.put("/permissions/{role_id}")
def set_permissions(role_id: str, body: RoleCodesIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Only a company administrator can change Project Monitoring permissions")
    role = db.get(Role, role_id)
    if not role or role.organization_id != a.user.organization_id:
        raise HTTPException(404, "Role not found")
    wanted = set(body.codes)
    unknown = wanted - set(R.ALL_CODES)
    if unknown:
        raise HTTPException(422, "Unknown permission: " + ", ".join(sorted(unknown)))
    perms = {p.code: p for p in db.scalars(select(Permission).where(Permission.code.in_(R.ALL_CODES)))}
    for c in wanted - set(perms):
        perms[c] = Permission(code=c)
        db.add(perms[c])
    db.flush()
    current = {p.permission.code: p for p in role.permissions if p.permission.code.startswith("pm.")}
    old = sorted(current)
    for c, link in current.items():
        if c not in wanted:
            db.delete(link)
    for c in wanted - set(current):
        db.add(RolePermission(role_id=role.id, permission_id=perms[c].id))
    db.flush()
    record(db, request, a.user, "monitoring.permissions_saved", role, old={"codes": old}, new={"codes": sorted(wanted)})
    return ok({"id": role.id, "codes": sorted(wanted)}, f"Permissions saved for {role.name}")



# ------------------------------------------------------------------ Admin: add / release projects as Ongoing (2026-11-19)
def need_admin(a: Access):
    if not a.admin:
        raise HTTPException(403, "Only Admin can do this")


def display_access(user=Depends(current_user), db=Depends(get_db, scope="function")):
    if not user.display_unit and not user.is_super_admin and 'organization' not in scopes(user, 'admin.users'):
        raise HTTPException(403, "Display Unit nomination required")
    return Access(db, user)


class CorridorPage(Input):
    holiday: str | None = Field(default=None, pattern=r"^(new-year|republic-day|independence-day|gandhi-jayanti|diwali|holi|eid|durga-puja|christmas|guru-nanak-jayanti|makar-sankranti|raksha-bandhan)$")
    inauguration: bool | None = None
    eventDate: str | None = Field(default=None, max_length=80)
    eventTime: str | None = Field(default=None, max_length=80)
    inauguratedBy: str | None = Field(default=None, max_length=200)
    eventDepartment: str | None = Field(default=None, max_length=150)
    projectPhotos: list[str | None] | None = Field(default=None, max_length=3)

    @field_validator("projectPhotos")
    @classmethod
    def valid_project_photos(cls, photos):
        import re
        if photos and any(photo is not None and not re.fullmatch(r"data:image/jpeg;base64,[A-Za-z0-9+/]+=*", photo) for photo in photos):
            raise ValueError("Invalid project photo")
        return photos

    safety: bool | None = None
    lastLti: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("lastLti")
    @classmethod
    def valid_lti_date(cls, value):
        if value is not None:
            try:
                date.fromisoformat(value)
            except ValueError:
                raise ValueError("Enter a valid last LTI date")
        return value

    inSlideshow: bool | None = None  # Missing on existing pages means included.
    template: int | None = Field(default=None, ge=0, le=3)
    birthday: bool | None = None
    retirement: bool | None = None
    designation: str | None = Field(default=None, max_length=160)
    slideImage: str | None = Field(default=None, pattern=r"^data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/]+=*$")
    portrait: str | None = Field(default=None, pattern=r"^data:image/(jpeg|png);base64,[A-Za-z0-9+/]+=*$")
    portraitX: float | None = Field(default=None, ge=0, le=100)
    portraitY: float | None = Field(default=None, ge=0, le=100)
    portraitZoom: float | None = Field(default=None, ge=1, le=2.5)
    title: str = Field(min_length=1, max_length=100, pattern=r"\S")
    text: str = Field(min_length=1, max_length=1200, pattern=r"\S")


class CorridorPlaylist(Input):
    pages: list[CorridorPage] = Field(max_length=100)
    previous: list[CorridorPage] = Field(max_length=100)


@router.get("/admin/corridor-tv")
def corridor_playlist(a: Access = Depends(display_access), db=Depends(get_db, scope="function")):
    return ok(settings_of(db, a.user.organization_id).corridor_pages or [])


@router.put("/admin/corridor-tv")
def save_corridor_playlist(body: CorridorPlaylist, request: Request, a: Access = Depends(display_access), db=Depends(get_db, scope="function")):
    performance.lock(db, a.user)
    for page in body.pages:
        if page.safety and page.inSlideshow is not False:
            if not page.lastLti:
                raise HTTPException(422, "Enter the last LTI date before adding the safety card to the slideshow")
            if date.fromisoformat(page.lastLti) > a.today:
                raise HTTPException(422, "The last LTI date cannot be in the future")
    settings = settings_of(db, a.user.organization_id)
    previous = settings.corridor_pages or []
    if previous != [page.model_dump(exclude_none=True) for page in body.previous]:
        raise HTTPException(409, "Another administrator updated the display. Reload the saved pages before editing.")
    settings.corridor_pages = [page.model_dump(exclude_none=True) for page in body.pages]
    record(db, request, a.user, "monitoring.corridor_tv_updated", a.user,
           old={"pages": previous}, new={"pages": settings.corridor_pages})
    return ok(settings.corridor_pages, "Display pages saved")


class DisplayCharacterIn(Input):
    character: str | None = Field(default=None, pattern=r"^(engineer|robot|elephant|engineer-woman|lion)$")
    greeting: str = Field(default="", max_length=120)


@router.get("/admin/corridor-tv/character")
def get_display_character(a: Access = Depends(display_access), db=Depends(get_db, scope="function")):
    return ok(settings_of(db, a.user.organization_id).display_character or {"character": None, "greeting": ""})


@router.put("/admin/corridor-tv/character")
def save_display_character(body: DisplayCharacterIn, request: Request, a: Access = Depends(display_access), db=Depends(get_db, scope="function")):
    need_admin(a)
    if body.character and not body.greeting.strip():
        raise HTTPException(422, "Select or enter a greeting for the display character")
    settings = settings_of(db, a.user.organization_id)
    old = settings.display_character
    settings.display_character = {"character": body.character, "greeting": body.greeting.strip() if body.character else ""}
    record(db, request, a.user, "monitoring.display_character_updated", a.user, old=old, new=settings.display_character)
    return ok(settings.display_character, "Display character saved")


def display_audio_path(organization_id):
    from app.services.evidence_files import base_dir
    return base_dir() / str(organization_id) / "display-audio.mp3"


def display_audio_type(head: bytes):
    if len(head) >= 12 and head[:4] in (b"RIFF", b"RF64") and head[8:12] == b"WAVE":
        return "audio/wav"
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xff and head[1] & 0xe0 == 0xe0):
        return "audio/mpeg"
    return None


@router.get("/admin/corridor-tv/audio")
def get_display_audio(a: Access = Depends(display_access)):
    from fastapi.responses import FileResponse, Response
    path = display_audio_path(a.user.organization_id)
    if not path.is_file():
        return Response(status_code=204)
    with path.open("rb") as sound:
        media_type = display_audio_type(sound.read(64)) or "application/octet-stream"
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-store"})


@router.put("/admin/corridor-tv/audio")
async def save_display_audio(request: Request, a: Access = Depends(display_access)):
    import os
    from app.services.evidence_files import Upload
    need_admin(a)
    upload = Upload()
    try:
        await upload.receive(request.stream(), None)
        if not display_audio_type(upload.head):
            raise HTTPException(422, "Choose a valid MP3 or WAV audio file.")
        path = display_audio_path(a.user.organization_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(upload.path, path)
    finally:
        upload.discard()
    return ok({"saved": True}, "Display sound saved")


@router.delete("/admin/corridor-tv/audio")
def delete_display_audio(a: Access = Depends(display_access)):
    need_admin(a)
    display_audio_path(a.user.organization_id).unlink(missing_ok=True)
    return ok({"saved": False}, "Display sound removed")


class QuickProjectIn(Input):
    """Only the name is needed; department, manager, cost and schedule may follow when available."""
    plant_level: bool = False
    at_no: str = Field(default="", max_length=60)
    at_date: date | None = None
    party: str = Field(default="", max_length=160)
    implementation_period: int | None = Field(default=None, ge=1, le=1200)
    implementation_unit: str = "Month"
    anticipated_finish: date | None = None
    actual_completion_date: date | None = None
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    department_id: str | None = None
    pm: str | None = None
    cost: float | None = Field(default=None, ge=0, lt=1_000_000)  # ₹ crore
    start: date | None = None
    finish: date | None = None
    description: str = Field(default="", max_length=4000)
    note: str = Field(default="", max_length=1000)


def mark_released(db, a: Access, p: Project, pm: PmProject, note: str):
    from datetime import datetime, timezone
    pm.admin_released, pm.released_by, pm.released_at, pm.release_note = True, a.name, datetime.now(timezone.utc), note.strip() or None
    if pm.stage < R.ONGOING:
        old = R.STAGES[pm.stage]
        pm.stage = R.ONGOING
        add_history(db, a, p.id, old, R.STAGES[R.ONGOING], "Released to Project Monitoring by Admin (details to follow)", note.strip())
        if not db.scalar(select(PmProgressLog.id).where(PmProgressLog.project_id == p.id).limit(1)):
            db.add(PmProgressLog(project_id=p.id, on_date=a.today, pct=Decimal(0)))
    else:
        add_history(db, a, p.id, R.STAGES[pm.stage], R.STAGES[pm.stage], "Released to Project Monitoring by Admin (details to follow)", note.strip())
    sync_project(db, p, pm, a.today)


PLANT_IMPORT_HEADERS = ["Project name", "Department code", "A/T number", "A/T date", "Executing agency",
                        "Start date", "Implementation period", "Period unit", "Anticipated finish", "Actual completion date", "Gross cost (₹ Cr)"]


@router.get("/admin/plant-upload-template")
def plant_upload_template(a: Access = Depends(access)):
    from io import BytesIO
    from openpyxl import Workbook
    from fastapi.responses import Response
    need_admin(a)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Plant AMR projects"
    sheet.append(PLANT_IMPORT_HEADERS)
    sheet.freeze_panes = "A2"
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = 24
    output = BytesIO()
    workbook.save(output)
    return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="plant_amr_template.xlsx"'})


@router.post("/admin/plant-upload")
async def plant_upload(request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from io import BytesIO
    from openpyxl import load_workbook
    from pydantic import ValidationError
    from sqlalchemy.exc import DataError, IntegrityError
    from itertools import islice
    need_admin(a)
    content = await request.body()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "File exceeds 5 MB")
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows)
        aliases = {"name of party": "executing agency", "gross cost": "gross cost (₹ cr)",
                   "gross cost (rs cr)": "gross cost (₹ cr)"}
        positions = {}
        for index, value in enumerate(headers):
            key = str(value or "").strip().casefold()
            key = aliases.get(key, key)
            if key in positions and key:
                raise ValueError(f"Duplicate column heading: {value}")
            if key:
                positions[key] = index
        if not all(name in positions for name in ("project name", "gross cost (₹ cr)")):
            raise ValueError("Project name and Gross cost (₹ Cr) column headings are required")
        sheet_rows = list(islice(rows, 1001))
        if len(sheet_rows) > 1000:
            raise ValueError("The file may contain at most 1,000 project rows")
        imported = 0
        warnings = []
        rejected = []
        nonempty = 0
        request.state.plant_upload = True
        for row_number, values in enumerate(sheet_rows, start=2):
            if not any(value is not None and str(value).strip() for value in values):
                continue
            nonempty += 1
            values = [values[positions[header.casefold()]] if header.casefold() in positions and positions[header.casefold()] < len(values) else None
                      for header in PLANT_IMPORT_HEADERS]
            name, dept_code, at_no, at_date, party, start, period, unit, anticipated, completed, cost = values
            def day(value):
                if hasattr(value, "hour") and hasattr(value, "date"):
                    return value.date()
                if isinstance(value, date):
                    return value
                if not value:
                    return None
                return date.fromisoformat(str(value).strip())
            try:
                if cost is None or not str(cost).strip():
                    raise ValueError("Gross cost is required")
                dept = None
                if dept_code is not None and str(dept_code).strip():
                    dept = db.scalar(select(OrganizationNode).where(
                        OrganizationNode.organization_id == a.user.organization_id, OrganizationNode.kind == "department",
                        OrganizationNode.is_active.is_(True), func.lower(func.trim(OrganizationNode.code)) == str(dept_code).strip().lower()))
                    if not dept:
                        raise ValueError("Department code is invalid")
                normalized_unit = {"months":"Month", "month":"Month", "weeks":"Week", "week":"Week"}.get(str(unit or "").strip().lower(), str(unit or "").strip())
                if normalized_unit and normalized_unit not in ("Month", "Week"):
                    raise ValueError("Period unit must be Month or Week")
                body = QuickProjectIn(plant_level=True, name=str(name or "").strip(), department_id=dept.id if dept else None, cost=cost,
                    at_no=str(at_no or "").strip(), at_date=day(at_date), party=str(party or "").strip(),
                    start=day(start), implementation_period=period,
                    implementation_unit=normalized_unit,
                    anticipated_finish=day(anticipated), actual_completion_date=day(completed))
                with db.begin_nested():
                    quick_project(body, request, a, db)
                    db.flush()
                imported += 1
                missing = [label for label, value in (("Department code", dept_code), ("A/T number", at_no), ("A/T date", at_date),
                           ("Executing agency", party), ("Start date", start), ("Implementation period", period),
                           ("Period unit", unit), ("Anticipated finish", anticipated), ("Actual completion date", completed)) if value is None or not str(value).strip()]
                if missing:
                    warnings.append({"row": row_number, "project": body.name, "missing": missing})
            except (HTTPException, ValidationError, ValueError, TypeError, DataError, IntegrityError) as exc:
                if isinstance(exc, HTTPException):
                    detail = str(exc.detail)
                elif isinstance(exc, ValidationError):
                    detail = "; ".join(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in exc.errors())
                elif isinstance(exc, (DataError, IntegrityError)):
                    detail = "Could not save this row because its data conflicts with existing records or database limits"
                else:
                    detail = str(exc)
                rejected.append({"row": row_number, "project": str(name or "").strip(), "reason": detail})
        if not nonempty:
            raise ValueError("The sheet contains no project rows")
        workbook.close()
    except Exception as exc:
        raise HTTPException(422, str(exc) or "Could not read the Excel file") from exc
    return ok({"imported": imported, "warnings": warnings, "rejected": rejected}, "Upload processed")


@router.post("/projects/quick", status_code=201)
def quick_project(body: QuickProjectIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Admin adds a project straight to Project Monitoring as Ongoing; the rest is filled in later."""
    need_admin(a)
    if not getattr(request.state, "plant_upload", False):
        if len(body.name.strip()) < 3:
            raise HTTPException(422, "Project name must contain at least 3 characters")
        if body.cost is not None and body.cost <= 0:
            raise HTTPException(422, "Estimated cost must be greater than zero")
    org = a.user.organization_id
    performance.lock(db, a.user)
    if body.plant_level:
        name = body.name.strip()
        duplicate_name = db.scalar(select(Project.id).where(
            Project.organization_id == org, Project.is_active.is_(True),
            func.lower(func.trim(Project.name)) == name.lower(),
        ).limit(1))
        if duplicate_name:
            raise HTTPException(409, "A project with this name already exists.")
        at_no = body.at_no.strip()
        if at_no:
            from app.models import MmAtRecord
            duplicate_po = db.scalar(select(PmProject.project_id).join(Project, Project.id == PmProject.project_id).where(
                PmProject.organization_id == org, Project.is_active.is_(True),
                func.lower(func.trim(PmProject.po_no)) == at_no.lower(),
            ).limit(1))
            duplicate_at = db.scalar(select(MmAtRecord.id).join(Project, Project.id == MmAtRecord.project_id).where(
                MmAtRecord.organization_id == org, Project.is_active.is_(True),
                func.lower(func.trim(MmAtRecord.at_no)) == at_no.lower(),
            ).limit(1))
            if duplicate_po or duplicate_at:
                raise HTTPException(409, "A project with this A/T number already exists.")
    st = settings_of(db, org)
    dept = department(db, org, body.department_id) if body.department_id else None
    pm_id = None
    if body.pm:
        e = db.get(Employee, body.pm)
        if not e or e.organization_id != org or e.deleted_at or e.status not in ("Active", "Transferred"):
            raise HTTPException(422, "The project manager must be an active employee")
        pm_id = e.id
    if body.plant_level:
        from app.api.v1.project_contract import completion
        if not getattr(request.state, "plant_upload", False) and (not body.department_id or not body.start or not body.implementation_period or body.implementation_unit not in ("Month", "Week")):
            raise HTTPException(422, "Department, start date and implementation period are required")
        if body.start and body.implementation_period and body.implementation_unit in ("Month", "Week"):
            body.finish = completion(body.start, body.implementation_period, body.implementation_unit)
        if body.actual_completion_date and ((body.start and body.actual_completion_date < body.start) or body.actual_completion_date > a.today):
            raise HTTPException(422, "Completion must be between the start date and today")
    if body.start and body.finish and body.finish <= body.start:
        raise HTTPException(422, "Scheduled completion must be after the start date")
    status = db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id == org, ProjectStatus.is_active.is_(True),
                                                   ProjectStatus.is_closed.is_(False)).order_by(ProjectStatus.code.desc()))
    if not status:
        raise HTTPException(422, "An active project status must be configured")
    project = Project(organization_id=org, code="PRJ_" + uuid.uuid4().hex[:16], name=body.name.strip(), status_id=status.id,
                      plant_id=dept.parent_id if dept else None, department_id=dept.id if dept else None, manager_id=pm_id,
                      start_date=body.start, planned_completion_date=body.finish,
                      project_value=(Decimal(str(body.cost)) * CRORE).quantize(Decimal("0.01")) if body.cost is not None else None,
                      description=body.description.strip() or None, lifecycle_status="Ongoing", created_by=a.user.id, updated_by=a.user.id)
    db.add(project)
    db.flush()
    pm = PmProject(project_id=project.id, organization_id=org, project_no=next_no(db, org, st.id_prefix, a.today), stage=R.REGISTRATION,
                   route=R.default_route(body.cost or 0, float(st.amr_threshold)), dropped=False, delay_reason="", progress=Decimal(0),
                   registered_on=a.today)
    db.add(pm)
    db.flush()
    add_history(db, a, project.id, "", R.STAGES[R.REGISTRATION], "Project added by Admin")
    if body.plant_level:
        pm.route = "plant"
        pm.po_no = body.at_no.strip() or None
        pm.expected_finish = body.anticipated_finish or body.finish
        project.loa_date = body.at_date
        project.contractor = body.party.strip() or None
        project.schedule_count = body.implementation_period
        project.schedule_unit = body.implementation_unit or None
    mark_released(db, a, project, pm, body.note or "Added by Admin as Ongoing; details to follow")
    if body.plant_level and body.actual_completion_date:
        record_completion_date(db, a, project, pm, body.actual_completion_date)
        add_history(db, a, project.id, R.STAGES[R.ONGOING], R.STAGES[R.COMPLETED], "Project completed", f"Actual completion date: {body.actual_completion_date}")
    db.flush()
    if body.cost:
        seed_project_capex(db, project.id, body.cost, body.start, body.finish)
    record(db, request, a.user, "monitoring.project_added_ongoing", project, new={"project_no": pm.project_no, "name": project.name})
    from app.services import project_kpa  # Project Manager KPAs for the new ongoing project
    if not getattr(request.state, "plant_upload", False) or pm_id:
        project_kpa.safe_sync(db, request, a.user, {project.id})
    return ok(detail(db, a, project.id), f"{project.name} added to Project Monitoring as Ongoing. Other details can be filled in later.")


class NoteIn(Input):
    note: str = Field(default="", max_length=1000)


@router.post("/projects/{pid}/release")
def release_project(pid: str, body: NoteIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Admin releases a registered project to Project Monitoring (Ongoing) before the Stage-II / LOA / contract details are in."""
    need_admin(a)
    p, pm = get_pair(db, a, pid)
    if pm.dropped:
        raise HTTPException(400, "A dropped project cannot be released")
    if pm.admin_released:
        raise HTTPException(400, "Already released by Admin")
    moved = pm.stage < R.ONGOING
    mark_released(db, a, p, pm, body.note)
    db.flush()
    record(db, request, a.user, "monitoring.project_released", p, new={"project_no": pm.project_no, "note": body.note.strip()})
    return ok(detail(db, a, pid), f"{p.name} is now in Project Monitoring{' as Ongoing' if moved else ''}; the remaining details can be filled in later")


@router.post("/projects/{pid}/unrelease")
def unrelease_project(pid: str, body: NoteIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Admin withdraws the release: the project shows in Monitoring again only when its details are complete."""
    need_admin(a)
    p, pm = get_pair(db, a, pid)
    if not pm.admin_released:
        raise HTTPException(400, "This project was not released by Admin")
    pm.admin_released = False
    add_history(db, a, pid, R.STAGES[pm.stage], R.STAGES[pm.stage], "Admin release withdrawn", body.note.strip())
    db.flush()
    record(db, request, a.user, "monitoring.project_release_withdrawn", p, new={"project_no": pm.project_no, "note": body.note.strip()})
    return ok(detail(db, a, pid), "Admin release withdrawn")


# ------------------------------------------------------------------ Plant Level AMR selection (2026-11-20)
class SelectionIn(Input):
    selected: bool
    note: str = Field(default="", max_length=1000)


@router.put("/projects/{pid}/monitor-selection")
def set_monitor_selection(pid: str, body: SelectionIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Admin chooses which Plant Level AMR projects (gross cost below the AMR threshold) are monitored."""
    from datetime import datetime, timezone
    need_admin(a)
    p, pm = get_pair(db, a, pid)
    if pm.dropped:
        raise HTTPException(400, "This project has been dropped")
    if bool(pm.monitor_selected) == body.selected:
        return ok(detail(db, a, pid), "No change")
    pm.monitor_selected = body.selected
    pm.selected_by, pm.selected_at = a.name, datetime.now(timezone.utc)
    action = "Selected for Project Monitoring by Admin" if body.selected else "Removed from Project Monitoring by Admin"
    add_history(db, a, pid, R.STAGES[pm.stage], R.STAGES[pm.stage], action, body.note.strip())
    db.flush()
    record(db, request, a.user, "monitoring.project_selection_changed", p,
           new={"project_no": pm.project_no, "selected": body.selected, "note": body.note.strip()})
    return ok(detail(db, a, pid), f"{p.name}: {action.lower()}")


# ------------------------------------------------------------------ Admin: planning access (CAPEX + S-Curve) per person
class PlanningAccessIn(Input):
    user_id: str
    project_id: str | None = None  # None = every project
    reason: str = Field(default="", max_length=1000)


@router.get("/planning-access")
def planning_access(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from app.models import PmPlanningAccess, User
    need_admin(a)
    org = a.user.organization_id
    users = {u.id: u for u in db.scalars(select(User).where(User.organization_id == org))}
    names = {u.id: u.full_name for u in users.values()}
    projects = {p.id: (m.business_no, p.name, p.manager_id) for p, m in db.execute(select(Project, PmProject).join(PmProject, PmProject.project_id == Project.id)
                                                                                    .where(Project.organization_id == org, Project.is_active.is_(True))).all()}
    emp_names = {e.id: e.full_name or e.employee_number for e in db.scalars(select(Employee).where(Employee.organization_id == org))}
    grants = [{"id": g.id, "user_id": g.user_id, "user": names.get(g.user_id), "project_id": g.project_id,
               "project": f"{projects[g.project_id][0]} · {projects[g.project_id][1]}" if g.project_id in projects else ("All projects" if not g.project_id else "—"),
               "reason": g.reason, "is_active": g.is_active, "granted_by": names.get(g.granted_by), "granted_at": iso(g.granted_at),
               "revoked_by": names.get(g.revoked_by), "revoked_at": iso(g.revoked_at)}
              for g in db.scalars(select(PmPlanningAccess).where(PmPlanningAccess.organization_id == org).order_by(PmPlanningAccess.granted_at.desc()))]
    managers = sorted([{"project": f"{no} · {name}", "manager": emp_names.get(mid)} for no, name, mid in projects.values() if mid], key=lambda x: x["project"])
    return ok({"grants": grants, "managers": managers,
               "users": sorted([{"id": u.id, "name": u.full_name} for u in users.values() if u.is_active and not u.is_super_admin], key=lambda x: x["name"].casefold()),
               "projects": sorted([{"id": k, "label": f"{v[0]} · {v[1]}"} for k, v in projects.items()], key=lambda x: x["label"])})


@router.post("/planning-access", status_code=201)
def grant_planning(body: PlanningAccessIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from app.models import PmPlanningAccess, User
    need_admin(a)
    org = a.user.organization_id
    u = db.get(User, body.user_id)
    if not u or u.organization_id != org or not u.is_active:
        raise HTTPException(422, "Choose an active user")
    if body.project_id:
        p = db.get(Project, body.project_id)
        if not p or p.organization_id != org or not p.is_active:
            raise HTTPException(422, "Choose an active project")
    if db.scalar(select(PmPlanningAccess.id).where(PmPlanningAccess.organization_id == org, PmPlanningAccess.user_id == u.id, PmPlanningAccess.is_active.is_(True),
                                                   PmPlanningAccess.project_id.is_(None) if not body.project_id else PmPlanningAccess.project_id == body.project_id)):
        raise HTTPException(409, f"{u.full_name} already has this planning access")
    g = PmPlanningAccess(organization_id=org, user_id=u.id, project_id=body.project_id, reason=body.reason.strip(), is_active=True, granted_by=a.user.id)
    db.add(g)
    db.flush()
    record(db, request, a.user, "monitoring.planning_access_granted", g, new={"user": u.full_name, "project": body.project_id or "all", "reason": body.reason.strip()})
    return ok({"id": g.id}, f"{u.full_name} can now create CAPEX and S-Curve plans for {'every project' if not body.project_id else 'this project'}")


@router.post("/planning-access/{gid}/revoke")
def revoke_planning(gid: str, body: NoteIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from datetime import datetime, timezone
    from app.models import PmPlanningAccess
    need_admin(a)
    g = db.get(PmPlanningAccess, gid)
    if not g or g.organization_id != a.user.organization_id or not g.is_active:
        raise HTTPException(404, "Active grant not found")
    g.is_active, g.revoked_by, g.revoked_at = False, a.user.id, datetime.now(timezone.utc)
    db.flush()
    record(db, request, a.user, "monitoring.planning_access_withdrawn", g, new={"note": body.note.strip()})
    return ok({"id": g.id}, "Planning access withdrawn")

def corporate_for_certificate(db, p, pm):
    from types import SimpleNamespace
    values = approval_map(db, [p.id]).get(p.id, {})
    return project_amr_category(p, pm or SimpleNamespace(route=R.default_route(cost_cr(p), float(settings_of(db, p.organization_id).amr_threshold))),
                                values, float(settings_of(db, p.organization_id).amr_threshold)) == "Corporate AMR"


def require_completion_certificate(db, user, p, pm):
    from app.models import PmProjectDocument
    if user.is_super_admin or "organization" in scopes(user, "admin.users") or not corporate_for_certificate(db, p, pm):
        return
    if not db.scalar(select(PmProjectDocument.id).where(PmProjectDocument.project_id == p.id,
            PmProjectDocument.kind == "completion", PmProjectDocument.deleted_at.is_(None)).limit(1)):
        raise HTTPException(422, "Upload the completion certificate before saving actual completion.")


def certificate_project(db, user, pid, write=False):
    a = Access(db, user)
    p, pm = get_pair(db, a, pid)
    if write and not a.can_on(pid, "corporate_amr", "edit"):
        a.need_on(pid, "ongoing", "edit")
    return p, pm, a


@router.get("/projects/{pid}/completion-certificates")
def certificates(pid: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.api.v1.mm import project_docs
    p, pm, a = certificate_project(db, user, pid)
    return ok({"corporate": corporate_for_certificate(db, p, pm), "admin": a.admin,
               "canUpload": a.can_on(pid, "ongoing", "edit") or a.can_on(pid, "corporate_amr", "edit"),
               "files": project_docs(db, [pid]).get(pid, {}).get("completion", [])})


@router.post("/projects/{pid}/completion-certificates")
async def upload_certificate(pid: str, filename: str, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.api.v1.mm import store_project_document
    p, pm, _ = certificate_project(db, user, pid, True)
    if not corporate_for_certificate(db, p, pm) or not 1 <= len(filename) <= 240:
        raise HTTPException(422, "Choose a completion certificate for a Corporate AMR project")
    return await store_project_document(db, request, p, user, "completion", filename)


@router.get("/projects/{pid}/completion-certificates/{doc_id}")
def view_certificate(pid: str, doc_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files
    from app.models import PmProjectDocument
    certificate_project(db, user, pid)
    doc = db.get(PmProjectDocument, doc_id)
    if not doc or doc.project_id != pid or doc.deleted_at or doc.kind != "completion":
        raise HTTPException(404, "Certificate not found")
    return evidence_files.response(doc, inline=doc.media_type in evidence_files.PREVIEWABLE)
