"""Role-Based Target Management API (/performance/targets/role). See services/role_targets.py.

Access
* HR/Admin: company administrators, or a Users & Roles role given targets.rkt.manage (and
  .approve / .override) on the Access tab. Super Admin: everything.
* Reporting Manager (from the org chart): team targets and achievement, recommends exceptions.
* Employee: own inherited KPAs and targets (actuals, remarks and evidence on the KPA screens)."""
from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal
from pathlib import PurePath
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import or_, select

from app.api.v1.auth import ok
from app.core.permissions import current_user
from app.db.base import utcnow
from app.db.session import get_db
from app.models import (
    AppraisalCycle, AppraisalPeriod, BusinessRole, Employee, EmployeeBusinessRole, EmployeeKpaPlan, KpaDefinition,
    MonthlyPerformance, OrganizationNode, Permission, Role, RolePermission,
)
from app.models.role_targets import (
    ALL_DEPARTMENTS, EVIDENCE, FREQUENCIES, TARGET_TYPES, EmployeeRoleTarget, EmployeeTargetException, RoleKpaTarget,
    RoleKpaTargetVersion, RoleTargetAudit, RoleTargetRevision, RoleTargetUpload,
)
from app.schemas.foundation import Input
from app.services import performance as perf
from app.services import role_targets as S

router = APIRouter(prefix="/performance/targets/role", tags=["Role-based target management"])


def access(user=Depends(current_user), db=Depends(get_db, scope="function")) -> S.Access:
    return S.Access(db, user)


def hr(a: S.Access):
    if not a.codes:
        raise HTTPException(403, "Only HR / Admin can open the Role–KPA–Target Master")


def iso(d):
    return d.isoformat() if d else None


# ------------------------------------------------------------------ meta
@router.get("/meta")
def meta(a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    cycles = list(db.scalars(select(AppraisalCycle).where(AppraisalCycle.organization_id == a.org).order_by(AppraisalCycle.start_date.desc())))
    today = perf.today(db, a.user)
    current = next((c for c in cycles if c.start_date <= today <= c.end_date), cycles[0] if cycles else None)
    data = {
        "cycles": [{"id": c.id, "name": c.name, "start": iso(c.start_date), "end": iso(c.end_date), "status": c.status} for c in cycles],
        "current_cycle_id": current.id if current else None,
        "frequencies": FREQUENCIES, "target_types": TARGET_TYPES, "evidence": EVIDENCE,
        "access": {"manage": a.manage, "approve": a.approve, "override": a.override, "admin": a.admin,
                   "hr": bool(a.codes), "manager": bool(a.user.employee_id and _team_ids(db, a))},
    }
    if a.codes:
        data["roles"] = [{"id": r.id, "name": r.name} for r in S.roles(db, a.org)]
        data["departments"] = [{"id": d.id, "name": d.name, "code": d.code} for d in S.departments(db, a.org)]
        data["kpas"] = [{"id": k.id, "code": k.code, "name": k.name, "category": k.category, "unit": S.unit_name(db, k),
                         "description": k.description or "", "evidence_required": k.evidence_required,
                         "frequency": k.reporting_frequency, "project_wise": k.project_wise}
                        for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == a.org,
                                                                        KpaDefinition.is_active.is_(True)).order_by(KpaDefinition.code))]
    return ok(data)


# ------------------------------------------------------------------ master lines
def line_json(db, line: RoleKpaTarget, names=None) -> dict:
    names = names or {}
    d = S.snapshot(line)
    d.update(id=line.id, version=line.version, status=line.status, approval_remarks=line.approval_remarks,
             department=("All departments" if line.department_key == ALL_DEPARTMENTS else names.get(line.department_key, "")),
             role=names.get(line.role_id, ""), duplicate_override=line.duplicate_override, weightage_override=line.weightage_override,
             submitted_by=S.user_name(db, line.submitted_by), submitted_at=iso(line.submitted_at),
             approved_by=S.user_name(db, line.approved_by), approved_at=iso(line.approved_at),
             updated_by=S.user_name(db, line.updated_by), updated_at=iso(line.updated_at),
             pending_revision=bool(db.scalar(select(RoleTargetRevision.id).where(RoleTargetRevision.line_id == line.id,
                                                                                 RoleTargetRevision.status == "Pending").limit(1))))
    return d


def name_map(db, org) -> dict:
    out = {d.id: d.name for d in S.departments(db, org)}
    out.update({r.id: r.name for r in db.scalars(select(BusinessRole).where(BusinessRole.organization_id == org))})
    return out


@router.get("/lines")
def lines(cycle_id: str, role_id: str | None = None, department_key: str | None = None, status: str | None = None,
          q: str | None = None, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    S.cycle_of(db, a, cycle_id)
    query = select(RoleKpaTarget).where(RoleKpaTarget.organization_id == a.org, RoleKpaTarget.cycle_id == cycle_id)
    if role_id:
        query = query.where(RoleKpaTarget.role_id == role_id)
    if department_key:
        query = query.where(RoleKpaTarget.department_key == department_key)
    if status:
        query = query.where(RoleKpaTarget.status == status)
    names = name_map(db, a.org)
    rows = [line_json(db, l, names) for l in db.scalars(query.order_by(RoleKpaTarget.role_id, RoleKpaTarget.department_key, RoleKpaTarget.kpa_code))]
    if q:
        needle = q.strip().lower()
        rows = [r for r in rows if needle in f"{r['kpa_code']} {r['kpa_name']} {r['role']} {r['department']} {r['target_description']}".lower()]
    rows.sort(key=lambda r: (r["role"].lower(), r["department_key"] != ALL_DEPARTMENTS, r["department"].lower(), r["kpa_code"]))
    groups = S.weightage_groups(db, a.org, cycle_id, role_id)
    for g in groups:
        g["role"] = names.get(g["role_id"], "")
    groups.sort(key=lambda g: (g["role"].lower(), g["department_key"] != ALL_DEPARTMENTS, g["department"].lower()))
    return ok({"rows": rows, "groups": groups})


class LineIn(Input):
    cycle_id: str
    department_id: str | None = None  # None = all departments
    role_id: str
    kpa_id: str
    target_description: str = Field(default="", max_length=2000)
    frequency: str
    target_type: str
    target_value: str = Field(min_length=1, max_length=200)
    unit: str | None = Field(default=None, max_length=60)
    weightage: str = Field(max_length=10)
    measurement_method: str = Field(default="", max_length=2000)
    evidence_requirement: str | None = None
    evidence_note: str = Field(default="", max_length=1000)
    effective_from: date | None = None
    effective_to: date | None = None
    override_reason: str | None = Field(default=None, max_length=1000)
    version: int | None = None


def prepare(db, a: S.Access, data: LineIn, line: RoleKpaTarget | None = None):
    """Validate one master line. Returns (fields, warnings); raises HTTPException with the reason."""
    cycle = S.cycle_of(db, a, data.cycle_id)
    role = db.get(BusinessRole, data.role_id)
    if not role or role.organization_id != a.org or not role.is_active or not role.code.startswith("SEC_"):
        raise HTTPException(422, "Choose a role created in Users & Roles")
    kpa = db.get(KpaDefinition, data.kpa_id)
    if not kpa or kpa.organization_id != a.org or not kpa.is_active:
        raise HTTPException(422, "Choose an active KPA from the KPA Library")
    key = ALL_DEPARTMENTS
    if data.department_id:
        dept = db.get(OrganizationNode, data.department_id)
        if not dept or dept.organization_id != a.org or dept.kind != "department" or not dept.is_active:
            raise HTTPException(422, "Choose an active department")
        key = dept.id
    evidence = data.evidence_requirement or ("Mandatory" if kpa.evidence_required else "Optional")
    start = data.effective_from or cycle.start_date
    S.validate_values(data.target_type, data.target_value, data.measurement_method, data.frequency, evidence, start, data.effective_to, cycle)
    weight = S.money(data.weightage)
    dup = S.exact_duplicate(db, a.org, cycle.id, key, role.id, kpa.id, line.id if line else None)
    if dup:
        raise HTTPException(409, f"KPA {kpa.code} is already mapped to {role.name} for this department and financial year "
                                 f"(status {dup.status}). The same KPA cannot be added twice; edit or revise that line instead.")
    warnings = S.duplicate_warnings(db, a.org, cycle.id, role.id, key, kpa, data.target_description, line.id if line else None)
    fields = dict(cycle_id=cycle.id, department_id=None if key == ALL_DEPARTMENTS else key, department_key=key, role_id=role.id,
                  kpa_id=kpa.id, kpa_code=kpa.code, kpa_name=kpa.name, kpa_category=kpa.category or "Other",
                  target_description=data.target_description.strip(), frequency=data.frequency, target_type=data.target_type,
                  target_value=data.target_value.strip(), unit=(data.unit if data.unit is not None else S.unit_name(db, kpa)).strip(),
                  weightage=weight, measurement_method=data.measurement_method.strip(), evidence_requirement=evidence,
                  evidence_note=data.evidence_note.strip(), effective_from=start, effective_to=data.effective_to)
    return fields, warnings


def check_override(a: S.Access, warnings, reason):
    if not warnings:
        return None
    if not (reason or "").strip():
        raise HTTPException(409, "Possible duplicate — " + "; ".join(warnings) + ". Change the entry, or enter an override reason (authorised Admin).")
    if not a.override:
        raise HTTPException(403, "Only an authorised Admin can override a duplicate warning")
    if len(reason.strip()) < 10:
        raise HTTPException(422, "Enter an override reason of at least 10 characters")
    return reason.strip()


def save_line(db, request, a: S.Access, data: LineIn, line: RoleKpaTarget | None = None, via="form"):
    fields, warnings = prepare(db, a, data, line)
    override = check_override(a, warnings, data.override_reason)
    old = S.snapshot(line) if line else None
    if line is None:
        line = RoleKpaTarget(organization_id=a.org, status="Draft", created_by=a.user.id)
        db.add(line)
    for k, v in fields.items():
        setattr(line, k, v)
    if override:
        line.duplicate_override = override
    line.updated_by = a.user.id
    db.flush()
    S.audit(db, request, a, "line.updated" if old else "line.created", "line", line.id, old, S.snapshot(line),
            override and f"Duplicate override: {override}", line.id)
    if override:
        S.audit(db, None, a, "line.duplicate_override", "line", line.id, None, {"warnings": warnings}, override, line.id)
    return line, warnings


@router.post("/lines/check")
def check_line(body: LineIn, a: S.Access = Depends(access), db=Depends(get_db, scope="function"), line_id: str | None = None):
    hr(a)
    line = _line(db, a, line_id) if line_id else None
    fields, warnings = prepare(db, a, body, line)
    return ok({"warnings": warnings, "can_override": a.override})


def _line(db, a, key) -> RoleKpaTarget:
    line = db.get(RoleKpaTarget, key)
    if not line or line.organization_id != a.org:
        raise HTTPException(404, "Master line not found")
    return line


@router.post("/lines", status_code=201)
def create_line(body: LineIn, request: Request, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("targets.rkt.manage", "Only HR / Admin can create master lines")
    perf.lock(db, a.user)
    line, warnings = save_line(db, request, a, body)
    return ok(line_json(db, line, name_map(db, a.org)), "Master line saved as draft")


@router.put("/lines/{key}")
def update_line(key: str, body: LineIn, request: Request, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("targets.rkt.manage", "Only HR / Admin can edit master lines")
    perf.lock(db, a.user)
    line = _line(db, a, key)
    if body.version is not None and body.version != line.version:
        raise HTTPException(409, "This line was changed by someone else. Reload and try again.")
    if line.status != "Draft":
        raise HTTPException(409, f"A {line.status} line cannot be edited directly. Use Revise target (approved / active lines) "
                                 "or Return to draft (submitted lines).")
    if (body.role_id, body.kpa_id, body.cycle_id) != (line.role_id, line.kpa_id, line.cycle_id) and line.revision_no > 1:
        raise HTTPException(422, "Role, KPA and financial year of a line with history cannot change")
    line, _ = save_line(db, request, a, body, line)
    return ok(line_json(db, line, name_map(db, a.org)), "Master line saved")


class DecisionIn(Input):
    remarks: str | None = Field(default=None, max_length=2000)
    override_reason: str | None = Field(default=None, max_length=1000)
    version: int | None = None


@router.post("/lines/{key}/action/{action}")
def line_action(key: str, action: Literal["submit", "approve", "return", "deactivate", "reactivate"], body: DecisionIn, request: Request,
                a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    perf.lock(db, a.user)
    line = _line(db, a, key)
    if body.version is not None and body.version != line.version:
        raise HTTPException(409, "This line was changed by someone else. Reload and try again.")
    old = S.snapshot(line)
    remarks = (body.remarks or "").strip() or None
    ref = None
    if action == "submit":
        a.need("targets.rkt.manage", "Only HR / Admin can submit master lines")
        if line.status != "Draft":
            raise HTTPException(409, "Only draft lines can be submitted")
        line.status, line.submitted_by, line.submitted_at = "Submitted", a.user.id, utcnow()
    elif action == "approve":
        a.need("targets.rkt.approve", "Only an authorised approver can approve master lines")
        if line.status != "Submitted":
            raise HTTPException(409, "Only submitted lines can be approved")
        line.status, line.approved_by, line.approved_at, line.approval_remarks = "Approved", a.user.id, utcnow(), remarks
        ref = S.approval_ref("RKT", line.id)
        if db.scalar(select(RoleKpaTargetVersion.id).where(RoleKpaTargetVersion.line_id == line.id,
                                                           RoleKpaTargetVersion.revision_no == line.revision_no)):
            line.revision_no += 1  # approved again after a return: a new version, the earlier one is kept
        db.add(RoleKpaTargetVersion(organization_id=a.org, line_id=line.id, revision_no=line.revision_no, snapshot=S.snapshot(line),
                                    apply_mode="new", effective_from=line.effective_from, reason=remarks or "Approved",
                                    approved_by=a.user.id))
    elif action == "return":
        a.need("targets.rkt.approve", "Only an authorised approver can return master lines")
        if line.status not in ("Submitted", "Approved"):
            raise HTTPException(409, "Only submitted or approved (not yet active) lines can be returned")
        if not remarks or len(remarks) < 3:
            raise HTTPException(422, "Enter the correction needed")
        line.status, line.approval_remarks = "Draft", remarks
    elif action == "deactivate":
        a.need("targets.rkt.manage", "Only HR / Admin can deactivate master lines")
        if line.status == "Inactive":
            raise HTTPException(409, "The line is already inactive")
        if not remarks or len(remarks) < 5:
            raise HTTPException(422, "Enter the reason for deactivating")
        line.status, line.approval_remarks = "Inactive", remarks
    else:  # reactivate: needs approval again
        a.need("targets.rkt.manage", "Only HR / Admin can reactivate master lines")
        if line.status != "Inactive":
            raise HTTPException(409, "Only inactive lines can be reactivated")
        if S.exact_duplicate(db, a.org, line.cycle_id, line.department_key, line.role_id, line.kpa_id, line.id):
            raise HTTPException(409, "Another line for this role, department, KPA and year exists")
        line.status = "Submitted"
        line.submitted_by, line.submitted_at = a.user.id, utcnow()
    line.updated_by = a.user.id
    db.flush()
    S.audit(db, request, a, f"line.{action}", "line", line.id, old, S.snapshot(line), remarks, line.id, approval_ref=ref)
    labels = {"submit": "Submitted for approval", "approve": "Approved — activate the role mapping once the weightage totals 100%",
              "return": "Returned to draft", "deactivate": "Line deactivated (employees keep their records)",
              "reactivate": "Sent for approval again"}
    return ok(line_json(db, line, name_map(db, a.org)), labels[action])


class ActivateIn(Input):
    cycle_id: str
    role_id: str
    department_key: str = ALL_DEPARTMENTS
    override_reason: str | None = Field(default=None, max_length=1000)


@router.post("/activate")
def activate(body: ActivateIn, request: Request, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    """Activate the approved lines of one Role + Department; employees then inherit them."""
    a.need("targets.rkt.approve", "Only an authorised approver can activate a role mapping")
    perf.lock(db, a.user)
    cycle = S.cycle_of(db, a, body.cycle_id)
    group = S.effective_lines(db, a.org, cycle.id, body.role_id, body.department_key)
    if body.department_key == ALL_DEPARTMENTS:
        group = [l for l in group if l.department_key == ALL_DEPARTMENTS]
    approved = [l for l in group if l.status == "Approved" and l.department_key == body.department_key]
    if not approved:
        raise HTTPException(409, "There are no approved lines to activate for this role and department")
    total = sum((Decimal(l.weightage) for l in group), Decimal(0))
    override = None
    if total != Decimal(100):
        if not (body.override_reason or "").strip():
            raise HTTPException(409, f"The KPA weightage for this role totals {S.fmt_weight(total)}%, not 100%. Correct it, "
                                     "or an authorised Admin may activate with an override reason.")
        if not a.override:
            raise HTTPException(403, "Only an authorised Admin can activate a role mapping whose weightage is not 100%")
        override = body.override_reason.strip()
        if len(override) < 10:
            raise HTTPException(422, "Enter an override reason of at least 10 characters")
    covered = 0
    for line in approved:
        old = S.snapshot(line)
        line.status, line.updated_by = "Active", a.user.id
        if override:
            line.weightage_override = override
        db.flush()
        S.ensure_role_mapping(db, request, a.user, line)  # role holders get the KPA line and inherit here
        S.apply_line(db, request, a, line)  # and anyone whose KPA line already existed
        covered += len(list(db.scalars(select(EmployeeRoleTarget.id).where(EmployeeRoleTarget.line_id == line.id))))
        S.audit(db, None, a, "line.activated", "line", line.id, old, S.snapshot(line), override, line.id,
                approval_ref=S.approval_ref("ACT", line.id))
    S.audit(db, request, a, "role.activated", "activation", body.role_id,
            None, {"cycle": cycle.name, "department_key": body.department_key, "lines": len(approved), "total": S.fmt_weight(total),
                   "employees": covered}, override and f"Weightage override: {override}")
    return ok({"activated": len(approved), "employees": covered},
              f"{len(approved)} line(s) activated; targets given to {covered} employee KPA line(s)")


@router.get("/lines/{key}/history")
def line_history(key: str, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    line = _line(db, a, key)
    versions = [{"revision_no": v.revision_no, "snapshot": v.snapshot, "apply_mode": v.apply_mode, "effective_from": iso(v.effective_from),
                 "reason": v.reason, "approved_by": S.user_name(db, v.approved_by), "approved_at": iso(v.approved_at)}
                for v in db.scalars(select(RoleKpaTargetVersion).where(RoleKpaTargetVersion.line_id == line.id)
                                    .order_by(RoleKpaTargetVersion.revision_no.desc()))]
    return ok({"versions": versions, "audit": [_audit_json(r) for r in db.scalars(
        select(RoleTargetAudit).where(RoleTargetAudit.line_id == line.id).order_by(RoleTargetAudit.at.desc()).limit(300))]})


# ------------------------------------------------------------------ revisions
class RevisionIn(Input):
    target_description: str | None = Field(default=None, max_length=2000)
    frequency: str | None = None
    target_type: str | None = None
    target_value: str | None = Field(default=None, max_length=200)
    unit: str | None = Field(default=None, max_length=60)
    weightage: str | None = Field(default=None, max_length=10)
    measurement_method: str | None = Field(default=None, max_length=2000)
    evidence_requirement: str | None = None
    evidence_note: str | None = Field(default=None, max_length=1000)
    effective_to: date | None = None
    apply_mode: Literal["new", "all"]
    effective_from: date
    reason: str = Field(min_length=10, max_length=2000)


@router.post("/lines/{key}/revisions", status_code=201)
def propose_revision(key: str, body: RevisionIn, request: Request, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("targets.rkt.manage", "Only HR / Admin can revise targets")
    perf.lock(db, a.user)
    line = _line(db, a, key)
    if line.status not in ("Approved", "Active"):
        raise HTTPException(409, "Only approved or active lines are revised; edit draft lines directly")
    if db.scalar(select(RoleTargetRevision.id).where(RoleTargetRevision.line_id == line.id, RoleTargetRevision.status == "Pending")):
        raise HTTPException(409, "A revision of this line is already waiting for approval")
    cycle = db.get(AppraisalCycle, line.cycle_id)
    old = {k: v for k, v in S.snapshot(line).items() if k in S.MASTER_FIELDS}
    new = dict(old)
    for f in S.MASTER_FIELDS:
        if f == "effective_from":
            continue
        v = getattr(body, f, None)
        if v is not None:
            new[f] = v.isoformat() if isinstance(v, date) else (v.strip() if isinstance(v, str) else v)
    if body.weightage is not None:
        new["weightage"] = S.fmt_weight(S.money(body.weightage))
    S.validate_values(new["target_type"], new["target_value"], new["measurement_method"], new["frequency"], new["evidence_requirement"],
                      line.effective_from, date.fromisoformat(new["effective_to"]) if new.get("effective_to") else None, cycle)
    if not (cycle.start_date <= body.effective_from <= cycle.end_date):
        raise HTTPException(422, f"The revision date must be within {cycle.name}")
    changed = {k: [old[k], new[k]] for k in new if new[k] != old[k]}
    if not changed:
        raise HTTPException(422, "Nothing changed")
    rev = RoleTargetRevision(organization_id=a.org, line_id=line.id, base_revision_no=line.revision_no, old_values=old, new_values=new,
                             apply_mode=body.apply_mode, effective_from=body.effective_from, reason=body.reason.strip(),
                             created_by=a.user.id, updated_by=a.user.id)
    db.add(rev)
    db.flush()
    S.audit(db, request, a, "revision.proposed", "revision", rev.id, old, {"changes": changed, "apply_mode": body.apply_mode,
                                                                           "effective_from": body.effective_from}, rev.reason, line.id)
    return ok(_revision_json(db, rev, line), "Revision sent for approval")


def _revision_json(db, r: RoleTargetRevision, line: RoleKpaTarget | None = None, names=None) -> dict:
    line = line or db.get(RoleKpaTarget, r.line_id)
    names = names or {}
    return {"id": r.id, "line_id": r.line_id, "kpa_code": line.kpa_code, "kpa_name": line.kpa_name, "role": names.get(line.role_id, ""),
            "department": "All departments" if line.department_key == ALL_DEPARTMENTS else names.get(line.department_key, ""),
            "base_revision_no": r.base_revision_no, "changes": {k: [r.old_values.get(k), v] for k, v in r.new_values.items() if r.old_values.get(k) != v},
            "apply_mode": r.apply_mode, "effective_from": iso(r.effective_from), "reason": r.reason, "status": r.status,
            "requested_by": S.user_name(db, r.created_by), "requested_at": iso(r.created_at), "decided_by": S.user_name(db, r.decided_by),
            "decided_at": iso(r.decided_at), "decision_remarks": r.decision_remarks, "affected_employees": r.affected_employees}


@router.get("/revisions")
def revisions(cycle_id: str | None = None, status: str | None = None, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    q = select(RoleTargetRevision, RoleKpaTarget).join(RoleKpaTarget, RoleTargetRevision.line_id == RoleKpaTarget.id).where(
        RoleTargetRevision.organization_id == a.org)
    if cycle_id:
        q = q.where(RoleKpaTarget.cycle_id == cycle_id)
    if status:
        q = q.where(RoleTargetRevision.status == status)
    names = name_map(db, a.org)
    return ok([_revision_json(db, r, l, names) for r, l in db.execute(q.order_by(RoleTargetRevision.created_at.desc()).limit(500))])


@router.post("/revisions/{key}/{action}")
def decide_revision(key: str, action: Literal["approve", "reject", "withdraw"], body: DecisionIn, request: Request,
                    a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    perf.lock(db, a.user)
    rev = db.get(RoleTargetRevision, key)
    if not rev or rev.organization_id != a.org:
        raise HTTPException(404, "Revision not found")
    if rev.status != "Pending":
        raise HTTPException(409, "This revision is already decided")
    line = db.get(RoleKpaTarget, rev.line_id)
    remarks = (body.remarks or "").strip() or None
    if action == "withdraw":
        if rev.created_by != a.user.id and not a.admin:
            raise HTTPException(403, "Only the person who proposed the revision can withdraw it")
        rev.status = "Withdrawn"
    elif action == "reject":
        a.need("targets.rkt.approve", "Only an authorised approver can reject revisions")
        if not remarks:
            raise HTTPException(422, "Enter the reason for rejecting")
        rev.status = "Rejected"
    else:
        a.need("targets.rkt.approve", "Only an authorised approver can approve revisions")
        if rev.base_revision_no != line.revision_no:
            raise HTTPException(409, "The line changed after this revision was proposed. Reject it and propose again.")
        new_weight = Decimal(rev.new_values["weightage"])
        if new_weight != Decimal(line.weightage) and line.status == "Active":
            others = [l for l in S.effective_lines(db, a.org, line.cycle_id, line.role_id, line.department_key) if l.id != line.id]
            total = sum((Decimal(l.weightage) for l in others), Decimal(0)) + new_weight
            if total != Decimal(100):
                if not (body.override_reason or "").strip() or not a.override:
                    raise HTTPException(409, f"After this revision the role's weightage would total {S.fmt_weight(total)}%, not 100%. "
                                             "Revise the other lines too, or an authorised Admin may approve with an override reason.")
                line.weightage_override = body.override_reason.strip()
        old = S.snapshot(line)
        for f in S.MASTER_FIELDS:
            if f in ("effective_from",):
                continue
            v = rev.new_values.get(f)
            if f == "weightage":
                v = Decimal(v)
            elif f == "effective_to":
                v = date.fromisoformat(v) if v else None
            setattr(line, f, v)
        line.revision_no += 1
        line.approved_by, line.approved_at, line.updated_by = a.user.id, utcnow(), a.user.id
        db.flush()
        db.add(RoleKpaTargetVersion(organization_id=a.org, line_id=line.id, revision_no=line.revision_no, snapshot=S.snapshot(line),
                                    apply_mode=rev.apply_mode, effective_from=rev.effective_from, reason=rev.reason, approved_by=a.user.id))
        affected = 0
        if rev.apply_mode == "all" and line.status == "Active":
            cycle = db.get(AppraisalCycle, line.cycle_id)
            for link in db.scalars(select(EmployeeRoleTarget).where(EmployeeRoleTarget.line_id == line.id, EmployeeRoleTarget.source == "Role")):
                plan = db.get(EmployeeKpaPlan, link.plan_id)
                before = {"target": link.target_value, "weightage": S.fmt_weight(link.weightage), "revision": link.revision_no}
                link.target_value, link.weightage, link.frequency = line.target_value, line.weightage, line.frequency
                link.target_type, link.unit, link.revision_no, link.updated_by = line.target_type, line.unit, line.revision_no, a.user.id
                S.write_targets(db, request, a, plan, cycle, line.target_value, line.weightage, line.frequency,
                                start=max(rev.effective_from, cycle.start_date), end=line.effective_to,
                                note=f"Revised in the Role–KPA–Target Master (version {line.revision_no}) from {rev.effective_from}")
                S.audit(db, None, a, "employee.revised", "employee_target", plan.id, before,
                        {"target": link.target_value, "weightage": S.fmt_weight(link.weightage), "revision": link.revision_no},
                        rev.reason, line.id, link.employee_id, S.approval_ref("REV", rev.id))
                affected += 1
        rev.affected_employees = affected
        rev.status = "Approved"
        S.audit(db, None, a, "line.revised", "line", line.id, old, S.snapshot(line), rev.reason, line.id,
                approval_ref=S.approval_ref("REV", rev.id))
    rev.decided_by, rev.decided_at, rev.decision_remarks, rev.updated_by = a.user.id, utcnow(), remarks, a.user.id
    db.flush()
    S.audit(db, request, a, f"revision.{action}", "revision", rev.id, None, {"status": rev.status, "affected": rev.affected_employees},
            remarks, line.id, approval_ref=S.approval_ref("REV", rev.id) if action == "approve" else None)
    msg = {"approve": f"Revision approved (version {line.revision_no})" + (
        f"; applied to {rev.affected_employees} employee(s)" if rev.apply_mode == "all" else "; applies to employees assigned from now on"),
        "reject": "Revision rejected", "withdraw": "Revision withdrawn"}[action]
    return ok(_revision_json(db, rev, line, name_map(db, a.org)), msg)


# ------------------------------------------------------------------ employee targets, my / team views
def _team_ids(db, a: S.Access) -> set:
    """The user's team from the org chart (direct / indirect reports, or their department as Head)."""
    return a.team_ids()


def _visible(db, a: S.Access, employee_id):
    if a.codes or employee_id == a.user.employee_id or employee_id in _team_ids(db, a):
        e = db.get(Employee, employee_id)
        if e and e.organization_id == a.org and not e.deleted_at:
            return e
    raise HTTPException(404, "Employee not found")


def _num(v):
    try:
        return Decimal(str(v).replace(",", "").strip().rstrip("%"))
    except Exception:
        return None


def achievement(db, plan_id, cycle, target_type) -> dict:
    rows = db.execute(select(MonthlyPerformance, AppraisalPeriod).join(AppraisalPeriod, MonthlyPerformance.period_id == AppraisalPeriod.id)
                      .where(MonthlyPerformance.plan_id == plan_id, AppraisalPeriod.cycle_id == cycle.id)).all()
    t_sum, a_sum, reported, due = Decimal(0), Decimal(0), 0, 0
    for row, _ in rows:
        if row.target not in (None, ""):
            due += 1
            if row.actual not in (None, ""):
                reported += 1
                if target_type in S.NUMERIC_TYPES and _num(row.target) is not None and _num(row.actual) is not None:
                    t_sum += _num(row.target)
                    a_sum += _num(row.actual)
    pct = None
    if target_type in S.NUMERIC_TYPES and t_sum:
        pct = float(round(a_sum / t_sum * 100, 1))
    elif due and target_type not in S.NUMERIC_TYPES:
        pct = round(reported / due * 100, 1)
    return {"target_total": float(t_sum), "actual_total": float(a_sum), "achievement_pct": pct, "months_due": due, "months_reported": reported}


def employee_rows(db, a: S.Access, employee: Employee, cycle) -> list[dict]:
    out = []
    from app.services.plan_scope import year_plans
    plans = year_plans(db, a.user, db.scalars(select(EmployeeKpaPlan).where(
        EmployeeKpaPlan.organization_id == a.org, EmployeeKpaPlan.employee_id == employee.id, EmployeeKpaPlan.effective_from <= cycle.end_date,
        or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= cycle.start_date)).order_by(EmployeeKpaPlan.kpa_code)))
    for p in plans:
        link = S.master_managed(db, p.id, cycle.id)
        line = db.get(RoleKpaTarget, link.line_id) if link else None
        open_exc = db.scalar(select(EmployeeTargetException).where(EmployeeTargetException.plan_id == p.id,
                                                                   EmployeeTargetException.cycle_id == cycle.id,
                                                                   EmployeeTargetException.status.in_(("Pending Recommendation", "Recommended"))))
        out.append({"plan_id": p.id, "kpa_code": p.kpa_code, "kpa_name": p.kpa_name, "unit": link.unit if link else p.unit_name,
                    "weightage": S.fmt_weight(link.weightage) if link else p.weightage,
                    "target": link.target_value if link else None, "frequency": link.frequency if link else None,
                    "target_type": link.target_type if link else None, "source": link.source if link else "Not from master",
                    "line_id": link.line_id if link else None, "master_version": link.revision_no if link else None,
                    "role_target": line.target_value if line else None, "measurement_method": line.measurement_method if line else "",
                    "evidence_requirement": line.evidence_requirement if line else ("Mandatory" if p.evidence_required else "Optional"),
                    "pending_exception": open_exc.status if open_exc else None,
                    **achievement(db, p.id, cycle, link.target_type if link else "Number")})
    return out


def role_names(db, org, employee_ids) -> dict[str, list[str]]:
    """Login roles assigned to each employee (User & Role Management), shown next to the name."""
    from app.models import Role, User, UserRole
    out: dict[str, list[str]] = {}
    if not employee_ids:
        return out
    for emp_id, name in db.execute(select(User.employee_id, Role.name).join(UserRole, UserRole.user_id == User.id)
                                   .join(Role, Role.id == UserRole.role_id)
                                   .where(User.organization_id == org, User.employee_id.in_(list(employee_ids)), User.is_active.is_(True))):
        if name not in out.setdefault(emp_id, []):
            out[emp_id].append(name)
    return {k: sorted(v, key=str.casefold) for k, v in out.items()}


@router.get("/employee/{employee_id}")
def employee_targets(employee_id: str, cycle_id: str, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    e = _visible(db, a, employee_id)
    cycle = S.cycle_of(db, a, cycle_id)
    rows = employee_rows(db, a, e, cycle)
    total = sum((Decimal(r["weightage"]) for r in rows if r["weightage"] not in (None, "")), Decimal(0))
    return ok({"employee": {"id": e.id, "name": e.full_name or e.employee_number, "employee_number": e.employee_number,
                            "roles": role_names(db, a.org, [e.id]).get(e.id, [])},
               "rows": rows, "weightage_total": S.fmt_weight(total),
               "can_recommend": a.is_manager_of(e.id), "can_raise": a.manage or a.is_manager_of(e.id)})


@router.get("/my")
def my_targets(request: Request, cycle_id: str, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    if not a.user.employee_id:
        return ok({"employee": None, "rows": []})
    from app.services.kpa_library import personal_plans
    cycle = S.cycle_of(db, a, cycle_id)
    plans = personal_plans(db, request, a.user, cycle)
    plan_by_id = {p["id"]: p for p in plans}
    result = employee_targets(a.user.employee_id, cycle_id, a, db)
    data = result["data"]
    # Master-managed plans may come from a dated business-role assignment rather
    # than a login role; preserve those active targets as well.
    day = perf.today(db, a.user)
    managed = {p.id for p in db.scalars(select(EmployeeKpaPlan).where(
        EmployeeKpaPlan.organization_id == a.org, EmployeeKpaPlan.employee_id == a.user.employee_id,
        EmployeeKpaPlan.effective_from <= day,
        or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= day)))}
    data["rows"] = [r for r in data["rows"] if r["plan_id"] in plan_by_id or (r["line_id"] and r["plan_id"] in managed)]
    for row in data["rows"]:
        plan = plan_by_id.get(row["plan_id"], {})
        row["sheet_months"] = plan.get("sheet_months")
        row["sheet_annual"] = plan.get("sheet_annual")
    data["weightage_total"] = S.fmt_weight(sum((Decimal(r["weightage"]) for r in data["rows"] if r["weightage"] not in (None, "")), Decimal(0)))
    return result


@router.get("/team")
def team_targets(cycle_id: str, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    cycle = S.cycle_of(db, a, cycle_id)
    out = []
    team = list(db.scalars(select(Employee).where(Employee.id.in_(_team_ids(db, a)), Employee.deleted_at.is_(None)).order_by(Employee.full_name)))
    roles = role_names(db, a.org, [e.id for e in team])
    for e in team:
        rows = employee_rows(db, a, e, cycle)
        pcts = [(Decimal(r["weightage"] or 0), r["achievement_pct"]) for r in rows if r["achievement_pct"] is not None]
        weight = sum((w for w, _ in pcts), Decimal(0))
        score = float(round(sum((w * Decimal(str(p)) for w, p in pcts), Decimal(0)) / weight, 1)) if weight else None
        out.append({"employee_id": e.id, "employee_number": e.employee_number, "name": e.full_name or e.employee_number,
                    "roles": roles.get(e.id, []), "kpas": len(rows), "from_master": sum(1 for r in rows if r["line_id"]), "exceptions": sum(1 for r in rows if r["source"] == "Exception"),
                    "weighted_achievement": score, "rows": rows})
    return ok(out)


# ------------------------------------------------------------------ exceptions
class ExceptionIn(Input):
    employee_id: str
    cycle_id: str
    plan_id: str
    revised_target: str = Field(min_length=1, max_length=200)
    revised_weightage: str | None = Field(default=None, max_length=10)
    effective_from: date
    effective_to: date | None = None
    reason: str = Field(min_length=10, max_length=2000)


def _exception_json(db, x: EmployeeTargetException, line: RoleKpaTarget | None = None) -> dict:
    line = line or db.get(RoleKpaTarget, x.line_id)
    return {"id": x.id, "employee_id": x.employee_id, "employee_number": x.employee_number, "employee_name": x.employee_name,
            "cycle_id": x.cycle_id, "line_id": x.line_id, "plan_id": x.plan_id, "kpa_code": line.kpa_code if line else "",
            "kpa_name": line.kpa_name if line else "", "original_target": x.original_target,
            "original_weightage": S.fmt_weight(x.original_weightage), "revised_target": x.revised_target,
            "revised_weightage": S.fmt_weight(x.revised_weightage) if x.revised_weightage is not None else None,
            "effective_from": iso(x.effective_from), "effective_to": iso(x.effective_to), "reason": x.reason, "status": x.status,
            "requested_by": S.user_name(db, x.created_by), "requested_at": iso(x.created_at),
            "recommended_by": S.user_name(db, x.recommended_by), "recommended_at": iso(x.recommended_at),
            "recommendation_remarks": x.recommendation_remarks, "approved_by": S.user_name(db, x.approved_by),
            "approved_at": iso(x.approved_at), "decision_remarks": x.decision_remarks, "approval_ref": x.approval_ref, "version": x.version}


@router.post("/exceptions", status_code=201)
def raise_exception(body: ExceptionIn, request: Request, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    perf.lock(db, a.user)
    e = _visible(db, a, body.employee_id)
    manager = a.is_manager_of(e.id)
    if not (manager or a.manage):
        raise HTTPException(403, "Only the employee's Reporting Manager or HR / Admin can raise a target exception")
    if e.id == a.user.employee_id:
        raise HTTPException(403, "You cannot raise a target exception for yourself")
    cycle = S.cycle_of(db, a, body.cycle_id)
    link = S.master_managed(db, body.plan_id, cycle.id)
    plan = db.get(EmployeeKpaPlan, body.plan_id)
    if not link or not plan or plan.employee_id != e.id:
        raise HTTPException(422, "Exceptions apply to KPAs inherited from the Role–KPA–Target Master")
    if db.scalar(select(EmployeeTargetException.id).where(EmployeeTargetException.plan_id == plan.id, EmployeeTargetException.cycle_id == cycle.id,
                                                          EmployeeTargetException.status.in_(("Pending Recommendation", "Recommended")))):
        raise HTTPException(409, "An exception for this KPA is already waiting for a decision")
    line = db.get(RoleKpaTarget, link.line_id)
    S.validate_values(line.target_type, body.revised_target, line.measurement_method, line.frequency, line.evidence_requirement,
                      body.effective_from, body.effective_to, cycle)
    weight = S.money(body.revised_weightage) if body.revised_weightage not in (None, "") else None
    x = EmployeeTargetException(
        organization_id=a.org, employee_id=e.id, employee_number=e.employee_number, employee_name=e.full_name or e.employee_number,
        cycle_id=cycle.id, line_id=line.id, plan_id=plan.id, original_target=line.target_value, original_weightage=line.weightage,
        revised_target=body.revised_target.strip(), revised_weightage=weight, effective_from=body.effective_from,
        effective_to=body.effective_to, reason=body.reason.strip(),
        status="Recommended" if manager else "Pending Recommendation", created_by=a.user.id, updated_by=a.user.id)
    if manager:
        x.recommended_by, x.recommended_at = a.user.id, utcnow()
    db.add(x)
    db.flush()
    S.audit(db, request, a, "exception.raised", "exception", x.id, {"target": line.target_value, "weightage": S.fmt_weight(line.weightage)},
            {"target": x.revised_target, "weightage": body.revised_weightage, "from": x.effective_from, "to": x.effective_to,
             "status": x.status}, x.reason, line.id, e.id)
    return ok(_exception_json(db, x, line), "Exception raised" + (" and recommended — waiting for HR / Admin approval" if manager
                                                                  else " — waiting for the Reporting Manager's recommendation"))


@router.get("/exceptions")
def exceptions(cycle_id: str | None = None, status: str | None = None, employee_id: str | None = None,
               a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    q = select(EmployeeTargetException).where(EmployeeTargetException.organization_id == a.org)
    if not a.codes:
        visible = _team_ids(db, a) | ({a.user.employee_id} if a.user.employee_id else set())
        q = q.where(EmployeeTargetException.employee_id.in_(visible))
    if cycle_id:
        q = q.where(EmployeeTargetException.cycle_id == cycle_id)
    if status:
        q = q.where(EmployeeTargetException.status == status)
    if employee_id:
        q = q.where(EmployeeTargetException.employee_id == employee_id)
    rows = []
    for x in db.scalars(q.order_by(EmployeeTargetException.created_at.desc()).limit(1000)):
        d = _exception_json(db, x)
        d["can_recommend"] = x.status == "Pending Recommendation" and a.is_manager_of(x.employee_id)
        d["can_approve"] = a.approve and x.status in ("Recommended", "Pending Recommendation") and x.employee_id != a.user.employee_id
        rows.append(d)
    return ok(rows)


@router.post("/exceptions/{key}/{action}")
def decide_exception(key: str, action: Literal["recommend", "approve", "reject", "withdraw"], body: DecisionIn, request: Request,
                     a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    perf.lock(db, a.user)
    x = db.get(EmployeeTargetException, key)
    if not x or x.organization_id != a.org:
        raise HTTPException(404, "Exception not found")
    if body.version is not None and body.version != x.version:
        raise HTTPException(409, "This exception was changed by someone else. Reload and try again.")
    if x.status not in ("Pending Recommendation", "Recommended"):
        raise HTTPException(409, f"This exception is already {x.status.lower()}")
    remarks = (body.remarks or "").strip() or None
    old = {"status": x.status}
    ref = None
    if action == "recommend":
        if x.status != "Pending Recommendation" or not a.is_manager_of(x.employee_id):
            raise HTTPException(403, "Only the employee's Reporting Manager can recommend this exception")
        x.status, x.recommended_by, x.recommended_at, x.recommendation_remarks = "Recommended", a.user.id, utcnow(), remarks
    elif action == "reject":
        if not (a.approve or (x.status == "Pending Recommendation" and a.is_manager_of(x.employee_id))):
            raise HTTPException(403, "Only HR / Admin (or the Reporting Manager before recommending) can reject")
        if not remarks:
            raise HTTPException(422, "Enter the reason for rejecting")
        x.status, x.decision_remarks = "Rejected", remarks
        x.approved_by, x.approved_at = a.user.id, utcnow()
    elif action == "withdraw":
        if x.created_by != a.user.id:
            raise HTTPException(403, "Only the person who raised the exception can withdraw it")
        x.status = "Withdrawn"
    else:
        a.need("targets.rkt.approve", "Only HR / Admin can approve target exceptions")
        if x.employee_id == a.user.employee_id and not a.super_admin:
            raise HTTPException(403, "You cannot approve an exception to your own target")
        if x.status == "Pending Recommendation":
            if not (body.override_reason or "").strip() or not a.override:
                raise HTTPException(409, "The Reporting Manager has not recommended this exception yet. An authorised Admin may "
                                         "approve without it by entering an override reason.")
            x.recommendation_remarks = f"Approved without recommendation (override): {body.override_reason.strip()}"
        ref = S.approval_ref("EXC", x.id)
        x.status, x.approved_by, x.approved_at, x.decision_remarks, x.approval_ref = "Approved", a.user.id, utcnow(), remarks, ref
        _apply_exception(db, request, a, x)
    x.updated_by = a.user.id
    db.flush()
    S.audit(db, request, a, f"exception.{action}", "exception", x.id, old, {"status": x.status}, remarks or body.override_reason,
            x.line_id, x.employee_id, ref)
    return ok(_exception_json(db, x), {"recommend": "Recommended — waiting for HR / Admin approval", "approve": "Exception approved and applied",
                                        "reject": "Exception rejected", "withdraw": "Exception withdrawn"}[action])


def _apply_exception(db, request, a: S.Access, x: EmployeeTargetException):
    """The employee's target changes for the exception's dates; the master is untouched."""
    cycle = db.get(AppraisalCycle, x.cycle_id)
    plan = db.get(EmployeeKpaPlan, x.plan_id)
    line = db.get(RoleKpaTarget, x.line_id)
    link = S.master_managed(db, plan.id, cycle.id)
    weight = x.revised_weightage if x.revised_weightage is not None else link.weightage
    before = {"target": link.target_value, "weightage": S.fmt_weight(link.weightage), "source": link.source}
    link.source, link.exception_id, link.target_value, link.weightage, link.updated_by = "Exception", x.id, x.revised_target, weight, a.user.id
    S.write_targets(db, request, a, plan, cycle, x.revised_target, weight, line.frequency, start=x.effective_from, end=x.effective_to,
                    note=f"Employee-specific exception {x.approval_ref} ({x.effective_from} to {x.effective_to or cycle.end_date})")
    if x.effective_to and x.effective_to < cycle.end_date:
        # After the exception ends, the role target applies again for the remaining months.
        from datetime import timedelta
        S.write_targets(db, request, a, plan, cycle, line.target_value, weight, line.frequency, start=x.effective_to + timedelta(days=1),
                        end=line.effective_to, note=f"Role target after exception {x.approval_ref}")
        db.get(EmployeeKpaPlan, plan.id)  # keep session state fresh
    S.audit(db, None, a, "employee.exception_applied", "employee_target", plan.id, before,
            {"target": link.target_value, "weightage": S.fmt_weight(link.weightage), "source": "Exception"}, x.reason, line.id, x.employee_id,
            x.approval_ref)


# ------------------------------------------------------------------ access (Users & Roles roles)
@router.get("/access")
def get_access(a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Only a company administrator can manage HR access to the target master")
    roles_ = [{"id": r.id, "name": r.name, "codes": sorted(p.permission.code for p in r.permissions if p.permission.code in S.CODES)}
              for r in db.scalars(select(Role).where(Role.organization_id == a.org).order_by(Role.name))]
    return ok({"codes": [{"code": c, "label": S.CODE_LABELS[c]} for c in S.CODES], "roles": roles_})


class CodesIn(Input):
    codes: list[str]


@router.put("/access/{role_id}")
def set_access(role_id: str, body: CodesIn, request: Request, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    if not a.admin:
        raise HTTPException(403, "Only a company administrator can manage HR access to the target master")
    role = db.get(Role, role_id)
    if not role or role.organization_id != a.org:
        raise HTTPException(404, "Role not found")
    wanted = set(body.codes)
    if wanted - set(S.CODES):
        raise HTTPException(422, "Unknown permission")
    perms = {p.code: p for p in db.scalars(select(Permission).where(Permission.code.in_(S.CODES)))}
    for c in wanted - set(perms):
        perms[c] = Permission(code=c)
        db.add(perms[c])
    db.flush()
    current = {p.permission.code: p for p in role.permissions if p.permission.code in S.CODES}
    for c, link in current.items():
        if c not in wanted:
            db.delete(link)
    for c in wanted - set(current):
        db.add(RolePermission(role_id=role.id, permission_id=perms[c].id))
    db.flush()
    S.audit(db, request, a, "access.saved", "access", role.id, {"role": role.name, "codes": sorted(current)},
            {"role": role.name, "codes": sorted(wanted)})
    return ok({"id": role.id, "codes": sorted(wanted)}, f"Target master access saved for {role.name}")


# ------------------------------------------------------------------ audit
def _audit_json(r: RoleTargetAudit) -> dict:
    return {"id": r.id, "at": iso(r.at), "user": r.user_name, "role": r.user_role, "action": r.action, "entity": r.entity,
            "entity_id": r.entity_id, "line_id": r.line_id, "employee_id": r.employee_id, "old": r.old_value, "new": r.new_value,
            "reason": r.reason, "approval_ref": r.approval_ref}


@router.get("/audit")
def audit_log(line_id: str | None = None, employee_id: str | None = None, action: str | None = None, limit: int = Query(500, le=5000),
              a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    q = select(RoleTargetAudit).where(RoleTargetAudit.organization_id == a.org)
    if line_id:
        q = q.where(RoleTargetAudit.line_id == line_id)
    if employee_id:
        q = q.where(RoleTargetAudit.employee_id == employee_id)
    if action:
        q = q.where(RoleTargetAudit.action.like(f"{action}%"))
    return ok([_audit_json(r) for r in db.scalars(q.order_by(RoleTargetAudit.at.desc()).limit(limit))])


# ------------------------------------------------------------------ dashboard and reports
def dashboard_data(db, a: S.Access, cycle) -> dict:
    names = name_map(db, a.org)
    lines_ = list(db.scalars(select(RoleKpaTarget).where(RoleKpaTarget.organization_id == a.org, RoleKpaTarget.cycle_id == cycle.id)))
    groups = S.weightage_groups(db, a.org, cycle.id)
    links = list(db.scalars(select(EmployeeRoleTarget).where(EmployeeRoleTarget.organization_id == a.org, EmployeeRoleTarget.cycle_id == cycle.id)))
    line_by_id = {l.id: l for l in lines_}
    covered_by_role: dict[str, set] = {}
    for link in links:
        line = line_by_id.get(link.line_id)
        if line:
            covered_by_role.setdefault(line.role_id, set()).add(link.employee_id)
    # Role holders now (assignments overlapping the year).
    holders = db.execute(select(EmployeeBusinessRole.role_id, Employee).join(Employee, EmployeeBusinessRole.employee_id == Employee.id).where(
        EmployeeBusinessRole.organization_id == a.org, Employee.deleted_at.is_(None), Employee.status.in_(("Active", "Transferred")),
        EmployeeBusinessRole.effective_from <= cycle.end_date,
        or_(EmployeeBusinessRole.effective_to.is_(None), EmployeeBusinessRole.effective_to >= cycle.start_date))).all()
    holders_by_role: dict[str, dict] = {}
    for rid, emp in holders:
        holders_by_role.setdefault(rid, {})[emp.id] = emp
    role_status = []
    for role in S.roles(db, a.org):
        mine = [l for l in lines_ if l.role_id == role.id and l.status != "Inactive"]
        role_groups = [g for g in groups if g["role_id"] == role.id]
        flags = []
        if not mine:
            flags.append("No KPA")
        if any(not (l.target_value or "").strip() for l in mine):
            flags.append("Incomplete target")
        if any(not g["ok"] for g in role_groups):
            flags.append("Weightage ≠ 100%")
        counts = {}
        for l in mine:
            counts[l.status] = counts.get(l.status, 0) + 1
        role_status.append({"role_id": role.id, "role": role.name, "lines": len(mine), "statuses": counts,
                            "groups": [{"department": g["department"], "total": g["total"], "ok": g["ok"]} for g in role_groups],
                            "holders": len(holders_by_role.get(role.id, {})), "covered": len(covered_by_role.get(role.id, set())),
                            "flags": flags or ["OK"]})
    # Department-wise role coverage.
    dept_cov = []
    active_keys = {(l.role_id, l.department_key) for l in lines_ if l.status == "Active"}
    for d in S.departments(db, a.org):
        roles_here, mapped, emps, covered = set(), set(), 0, 0
        for rid, people in holders_by_role.items():
            members = [e for e in people.values() if e.department_id == d.id]
            if not members or not names.get(rid):
                continue
            roles_here.add(rid)
            if (rid, d.id) in active_keys or (rid, ALL_DEPARTMENTS) in active_keys:
                mapped.add(rid)
            emps += len(members)
            covered += sum(1 for e in members if e.id in covered_by_role.get(rid, set()))
        if roles_here:
            dept_cov.append({"department": d.name, "roles": len(roles_here), "roles_mapped": len(mapped),
                             "roles_missing": sorted(names.get(r, "") for r in roles_here - mapped), "employees": emps, "employees_covered": covered})
    # Duplicate alerts.
    dups = []
    kpas = list(db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == a.org, KpaDefinition.is_active.is_(True))))
    seen: dict[str, KpaDefinition] = {}
    for k in kpas:
        n = S.norm(k.name)
        if n in seen:
            dups.append({"kind": "KPA Library", "detail": f"{seen[n].code} and {k.code} have the same name \"{k.name}\""})
        else:
            seen[n] = k
    for l in lines_:
        if l.duplicate_override:
            dups.append({"kind": "Override", "detail": f"{names.get(l.role_id, '')}: {l.kpa_code} {l.kpa_name} saved with override — {l.duplicate_override}"})
    by_role: dict[str, list] = {}
    for l in lines_:
        if l.status != "Inactive":
            by_role.setdefault(l.role_id, []).append(l)
    import difflib
    for rid, items in by_role.items():
        for i, x in enumerate(items):
            for y in items[i + 1:]:
                if x.kpa_id != y.kpa_id and difflib.SequenceMatcher(None, S.norm(x.kpa_name), S.norm(y.kpa_name)).ratio() >= S.SIMILARITY:
                    dups.append({"kind": "Similar in role", "detail": f"{names.get(rid, '')}: {x.kpa_code} \"{x.kpa_name}\" ≈ {y.kpa_code} \"{y.kpa_name}\""})
    pending = {
        "lines_submitted": sum(1 for l in lines_ if l.status == "Submitted"),
        "lines_approved_not_active": sum(1 for l in lines_ if l.status == "Approved"),
        "revisions": len(list(db.scalars(select(RoleTargetRevision.id).join(RoleKpaTarget, RoleTargetRevision.line_id == RoleKpaTarget.id)
                                         .where(RoleKpaTarget.cycle_id == cycle.id, RoleTargetRevision.status == "Pending")))),
        "exceptions_recommendation": 0, "exceptions_approval": 0,
    }
    exc = list(db.scalars(select(EmployeeTargetException).where(EmployeeTargetException.organization_id == a.org,
                                                                EmployeeTargetException.cycle_id == cycle.id)))
    pending["exceptions_recommendation"] = sum(1 for x in exc if x.status == "Pending Recommendation")
    pending["exceptions_approval"] = sum(1 for x in exc if x.status == "Recommended")
    # Achievement: employee → department → role.
    emp_rows = []
    for emp_id in {l.employee_id for l in links}:
        emp = db.get(Employee, emp_id)
        mine = [l for l in links if l.employee_id == emp_id]
        weighted, wsum = Decimal(0), Decimal(0)
        roles_of = set()
        for link in mine:
            ach = achievement(db, link.plan_id, cycle, link.target_type)
            line = line_by_id.get(link.line_id)
            if line:
                roles_of.add(names.get(line.role_id, ""))
            if ach["achievement_pct"] is not None:
                weighted += Decimal(link.weightage) * Decimal(str(ach["achievement_pct"]))
                wsum += Decimal(link.weightage)
        emp_rows.append({"employee_id": emp_id, "employee_number": emp.employee_number, "name": emp.full_name or emp.employee_number,
                         "department": names.get(emp.department_id, ""), "roles": ", ".join(sorted(roles_of)), "kpas": len(mine),
                         "exceptions": sum(1 for l in mine if l.source in ("Exception", "Legacy")),
                         "achievement_pct": float(round(weighted / wsum, 1)) if wsum else None})
    emp_rows.sort(key=lambda r: r["name"].lower())

    def roll(key):
        agg: dict[str, list] = {}
        for r in emp_rows:
            for k in (r[key].split(", ") if key == "roles" else [r[key]]):
                agg.setdefault(k or "—", []).append(r)
        return [{"name": k, "employees": len(v),
                 "achievement_pct": round(sum(x["achievement_pct"] for x in v if x["achievement_pct"] is not None) /
                                          max(1, sum(1 for x in v if x["achievement_pct"] is not None)), 1)
                 if any(x["achievement_pct"] is not None for x in v) else None} for k, v in sorted(agg.items())]

    return {"cycle": {"id": cycle.id, "name": cycle.name},
            "totals": {"lines": len(lines_), "active": sum(1 for l in lines_ if l.status == "Active"),
                       "roles": len(role_status), "roles_no_kpa": sum(1 for r in role_status if "No KPA" in r["flags"]),
                       "roles_weightage_issue": sum(1 for r in role_status if "Weightage ≠ 100%" in r["flags"]),
                       "employees_covered": len({l.employee_id for l in links}), "exceptions": sum(1 for x in exc if x.status == "Approved"),
                       "duplicates": len(dups), "pending": sum(pending.values())},
            "role_status": role_status, "department_coverage": dept_cov, "duplicates": dups, "pending": pending,
            "achievement_employee": emp_rows, "achievement_department": roll("department"), "achievement_role": roll("roles")}


@router.get("/dashboard")
def dashboard(cycle_id: str, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    return ok(dashboard_data(db, a, S.cycle_of(db, a, cycle_id)))


@router.get("/coverage/{role_id}")
def coverage(role_id: str, cycle_id: str, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    """Employees covered automatically under one role."""
    hr(a)
    cycle = S.cycle_of(db, a, cycle_id)
    names = name_map(db, a.org)
    out = {}
    for link, line in db.execute(select(EmployeeRoleTarget, RoleKpaTarget).join(RoleKpaTarget, EmployeeRoleTarget.line_id == RoleKpaTarget.id)
                                 .where(RoleKpaTarget.role_id == role_id, EmployeeRoleTarget.cycle_id == cycle.id)):
        emp = db.get(Employee, link.employee_id)
        row = out.setdefault(emp.id, {"employee_id": emp.id, "employee_number": emp.employee_number, "name": emp.full_name or emp.employee_number,
                                      "department": names.get(emp.department_id, ""), "kpas": 0, "exceptions": 0})
        row["kpas"] += 1
        row["exceptions"] += link.source != "Role"
    return ok(sorted(out.values(), key=lambda r: r["name"].lower()))


def _xlsx(title, headers, rows, filename):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E78")
    for r in rows:
        ws.append([("" if v is None else v) for v in r])
    for i, h in enumerate(headers, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = max(12, min(48, len(str(h)) + 4))
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(filename)})


REPORTS = ("role_status", "department_coverage", "duplicates", "exceptions", "pending", "achievement_role", "achievement_department",
           "achievement_employee", "revisions", "audit")


@router.get("/reports/{kind}.xlsx")
def report(kind: str, cycle_id: str, request: Request, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    if kind not in REPORTS:
        raise HTTPException(404, "Unknown report")
    cycle = S.cycle_of(db, a, cycle_id)
    d = dashboard_data(db, a, cycle) if kind in ("role_status", "department_coverage", "duplicates", "pending", "achievement_role",
                                                 "achievement_department", "achievement_employee") else None
    if kind == "role_status":
        headers = ["Role", "Lines", "Status counts", "Weightage by department", "Role holders", "Employees covered", "Flags"]
        rows = [[r["role"], r["lines"], ", ".join(f"{k}: {v}" for k, v in r["statuses"].items()),
                 "; ".join(f"{g['department']}: {g['total']}%" for g in r["groups"]), r["holders"], r["covered"], ", ".join(r["flags"])]
                for r in d["role_status"]]
    elif kind == "department_coverage":
        headers = ["Department", "Roles held", "Roles mapped", "Roles without mapping", "Employees", "Employees covered"]
        rows = [[r["department"], r["roles"], r["roles_mapped"], ", ".join(r["roles_missing"]), r["employees"], r["employees_covered"]]
                for r in d["department_coverage"]]
    elif kind == "duplicates":
        headers, rows = ["Type", "Detail"], [[r["kind"], r["detail"]] for r in d["duplicates"]]
    elif kind == "pending":
        headers, rows = ["Item", "Count"], [[k.replace("_", " ").capitalize(), v] for k, v in d["pending"].items()]
    elif kind.startswith("achievement_"):
        if kind == "achievement_employee":
            headers = ["Employee No.", "Name", "Department", "Roles", "KPAs", "Exceptions", "Weighted achievement %"]
            rows = [[r["employee_number"], r["name"], r["department"], r["roles"], r["kpas"], r["exceptions"], r["achievement_pct"]]
                    for r in d[kind]]
        else:
            headers = ["Role" if kind == "achievement_role" else "Department", "Employees", "Average achievement %"]
            rows = [[r["name"], r["employees"], r["achievement_pct"]] for r in d[kind]]
    elif kind == "exceptions":
        headers = ["Employee No.", "Employee", "KPA", "Original target", "Revised target", "Original weightage", "Revised weightage",
                   "From", "To", "Reason", "Status", "Recommended by", "Approved by", "Approval ref"]
        rows = [[x["employee_number"], x["employee_name"], f"{x['kpa_code']} {x['kpa_name']}", x["original_target"], x["revised_target"],
                 x["original_weightage"], x["revised_weightage"], x["effective_from"], x["effective_to"], x["reason"], x["status"],
                 x["recommended_by"], x["approved_by"], x["approval_ref"]]
                for x in (_exception_json(db, e) for e in db.scalars(select(EmployeeTargetException).where(
                    EmployeeTargetException.organization_id == a.org, EmployeeTargetException.cycle_id == cycle.id)))]
    elif kind == "revisions":
        headers = ["KPA", "Role", "Department", "Changes", "Apply to", "Effective from", "Reason", "Status", "Requested by", "Decided by",
                   "Employees affected"]
        rows = [[f"{r['kpa_code']} {r['kpa_name']}", r["role"], r["department"], "; ".join(f"{k}: {v[0]} → {v[1]}" for k, v in r["changes"].items()),
                 "All mapped employees" if r["apply_mode"] == "all" else "New assignments only", r["effective_from"], r["reason"], r["status"],
                 r["requested_by"], r["decided_by"], r["affected_employees"]] for r in revisions(cycle_id, None, a, db)["data"]]
    else:
        headers = ["Date / time", "User", "Role", "Action", "Old value", "New value", "Reason", "Approval ref"]
        rows = [[r.at.isoformat() if r.at else "", r.user_name, r.user_role, r.action, _flat(r.old_value), _flat(r.new_value), r.reason,
                 r.approval_ref] for r in db.scalars(select(RoleTargetAudit).where(RoleTargetAudit.organization_id == a.org)
                                                     .order_by(RoleTargetAudit.at.desc()).limit(20000))]
    S.audit(db, request, a, "report.downloaded", "report", None, None, {"report": kind, "cycle": cycle.name})
    return _xlsx(kind.replace("_", " ").title(), headers, rows, f"{kind}-{cycle.name}.xlsx")


def _flat(v):
    if v is None:
        return ""
    if isinstance(v, dict):
        return "; ".join(f"{k}: {x}" for k, x in v.items())
    return str(v)


# ------------------------------------------------------------------ Excel bulk upload / download
TEMPLATE = ["Financial Year", "Department", "Role", "KPA Code", "KPA Name", "Target Description", "Target Frequency", "Target Type",
            "Target Value", "Unit of Measurement", "Weightage", "Measurement Method / Calculation Formula", "Evidence Requirement",
            "Effective From", "Effective To", "Override Reason"]
MANDATORY = {"Financial Year", "Department", "Role", "KPA Code", "Target Frequency", "Target Type", "Target Value", "Weightage", "Effective From"}


@router.get("/template.xlsx")
def template(a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("targets.rkt.manage", "Only HR / Admin can download the upload template")
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "Role-KPA-Targets"
    ws.append(TEMPLATE)
    for i, c in enumerate(ws[1], start=1):
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="C00000" if TEMPLATE[i - 1] in MANDATORY else "1F4E78")
        ws.column_dimensions[c.column_letter].width = 24
    cycles = list(db.scalars(select(AppraisalCycle).where(AppraisalCycle.organization_id == a.org).order_by(AppraisalCycle.start_date.desc())))
    ws.append([cycles[0].name if cycles else "2026-27", "All", "Project Manager", "5002072", "", "Monthly DPMS update", "Monthly", "Percentage",
               "100", "%", "20", "", "Mandatory", cycles[0].start_date if cycles else "", "", ""])
    lists = wb.create_sheet("Lists")
    columns = {"Financial Years": [c.name for c in cycles], "Departments": ["All"] + [d.name for d in S.departments(db, a.org)],
               "Roles": [r.name for r in S.roles(db, a.org)], "Frequencies": list(FREQUENCIES), "Target Types": list(TARGET_TYPES),
               "Evidence": list(EVIDENCE)}
    kpas = list(db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == a.org, KpaDefinition.is_active.is_(True)).order_by(KpaDefinition.code)))
    columns["KPA Codes"] = [k.code for k in kpas]
    columns["KPA Names"] = [k.name for k in kpas]
    for col, (title, values) in enumerate(columns.items(), start=1):
        lists.cell(1, col, title).font = Font(bold=True)
        for r, v in enumerate(values, start=2):
            lists.cell(r, col, v)
        lists.column_dimensions[lists.cell(1, col).column_letter].width = 28
    for header, list_col in (("Target Frequency", "D"), ("Target Type", "E"), ("Evidence Requirement", "F")):
        n = len(columns[{"D": "Frequencies", "E": "Target Types", "F": "Evidence"}[list_col]]) + 1
        dv = DataValidation(type="list", formula1=f"=Lists!${list_col}$2:${list_col}${n}", allow_blank=True)
        ws.add_data_validation(dv)
        letter = ws.cell(1, TEMPLATE.index(header) + 1).column_letter
        dv.add(f"{letter}2:{letter}2000")
    notes = wb.create_sheet("Instructions")
    for line in ["Red headers are mandatory. One row per Financial Year + Department + Role + KPA.",
                 "Department: a department name or code, or All for every department.",
                 "Role: a role created in Users & Roles. KPA Code: from the KPA Library (KPA Name is checked when given).",
                 "Target Frequency: Monthly / Quarterly / Half-Yearly / Annual. Target Type: Number / Percentage / Amount / Text / Milestone / Formula.",
                 "Number, Percentage and Amount targets must be numbers. A Formula target needs the calculation formula, e.g. [Actual] / [Target] * 100.",
                 "Weightage 0–100; the lines of each Role + Department should total 100% before activation.",
                 "Dates as DD-MM-YYYY or YYYY-MM-DD within the financial year. Rows are saved as Draft; submit and approve them on the screen.",
                 "Override Reason: only when an authorised Admin saves despite a duplicate / similar KPA warning.",
                 "The sample row (row 2) must be replaced or deleted before uploading."]:
        notes.append([line])
    notes.column_dimensions["A"].width = 140
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=role-kpa-target-template.xlsx"})


@router.get("/export.xlsx")
def export_master(cycle_id: str, request: Request, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    cycle = S.cycle_of(db, a, cycle_id)
    names = name_map(db, a.org)
    rows = []
    for l in db.scalars(select(RoleKpaTarget).where(RoleKpaTarget.organization_id == a.org, RoleKpaTarget.cycle_id == cycle.id)
                        .order_by(RoleKpaTarget.role_id, RoleKpaTarget.kpa_code)):
        rows.append([cycle.name, "All" if l.department_key == ALL_DEPARTMENTS else names.get(l.department_key, ""), names.get(l.role_id, ""),
                     l.kpa_code, l.kpa_name, l.target_description, l.frequency, l.target_type, l.target_value, l.unit, float(l.weightage),
                     l.measurement_method, l.evidence_requirement, l.effective_from, l.effective_to, "", l.kpa_category, l.status,
                     l.approval_remarks, l.revision_no])
    S.audit(db, request, a, "master.downloaded", "upload", None, None, {"cycle": cycle.name, "rows": len(rows)})
    return _xlsx("Role-KPA-Targets", TEMPLATE + ["KPA Category", "Status", "Approval Remarks", "Version"], rows,
                 f"role-kpa-target-master-{cycle.name}.xlsx")


def _cell_date(v):
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise HTTPException(422, f"'{s}' is not a date (use DD-MM-YYYY)")


def _pick(options, value, label):
    v = str(value or "").strip().lower()
    for o in options:
        if o.lower() == v:
            return o
    raise HTTPException(422, f"{label} must be one of {', '.join(options)}")


@router.post("/upload")
async def upload(request: Request, filename: str = Query(min_length=1, max_length=240), dry_run: bool = False,
                 a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("targets.rkt.manage", "Only HR / Admin can upload the Role–KPA–Target Master")
    filename = PurePath(filename.replace("\\", "/")).name
    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(422, "Upload the .xlsx template")
    body = await request.body()
    if len(body) > 10 * 1024 * 1024:
        raise HTTPException(413, "The file is larger than 10 MB")
    if not body.startswith(b"PK\x03\x04"):
        raise HTTPException(422, "The file is not a valid Excel (.xlsx) workbook")
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(body), read_only=True, data_only=True)
    except Exception:
        raise HTTPException(422, "The Excel file could not be read")
    ws = wb["Role-KPA-Targets"] if "Role-KPA-Targets" in wb.sheetnames else wb.worksheets[0]
    rows_iter = ws.iter_rows(values_only=True)
    header = [str(h or "").strip() for h in next(rows_iter, [])]
    lowered = [h.lower() for h in header]
    missing = [h for h in MANDATORY if h.lower() not in lowered]
    if missing:
        raise HTTPException(422, "The upload template is missing mandatory column(s): " + ", ".join(sorted(missing)))
    col = {h: lowered.index(h.lower()) for h in TEMPLATE if h.lower() in lowered}
    perf.lock(db, a.user)
    cycles = {c.name.strip().lower(): c for c in db.scalars(select(AppraisalCycle).where(AppraisalCycle.organization_id == a.org))}
    depts = {}
    for d in S.departments(db, a.org):
        depts[d.name.strip().lower()] = d
        depts[(d.code or "").strip().lower()] = d
    roles_ = {r.name.strip().lower(): r for r in S.roles(db, a.org)}
    kpas = {k.code.strip().lower(): k for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == a.org, KpaDefinition.is_active.is_(True)))}
    results, seen = [], {}
    ok_count = err_count = total = 0
    for number, raw in enumerate(rows_iter, start=2):
        values = {h: (raw[i] if i < len(raw) else None) for h, i in col.items()}
        if all(v in (None, "") for v in values.values()):
            continue
        total += 1
        record = {h: (v.isoformat() if isinstance(v, (date, datetime)) else v) for h, v in values.items()}
        errors = []
        try:
            fy = cycles.get(str(values.get("Financial Year") or "").strip().lower())
            if not fy:
                raise HTTPException(422, f"Financial Year '{values.get('Financial Year')}' does not exist")
            dname = str(values.get("Department") or "").strip()
            dept = None if dname.lower() in ("all", "all departments") else depts.get(dname.lower())
            if dname.lower() not in ("all", "all departments") and not dept:
                raise HTTPException(422, f"Department '{dname}' does not exist")
            role = roles_.get(str(values.get("Role") or "").strip().lower())
            if not role:
                raise HTTPException(422, f"Role '{values.get('Role')}' is not a role in Users & Roles")
            code = str(values.get("KPA Code") or "").strip()
            if code.endswith(".0"):
                code = code[:-2]
            kpa = kpas.get(code.lower())
            if not kpa:
                raise HTTPException(422, f"KPA Code '{code}' is not an active KPA in the KPA Library")
            given_name = str(values.get("KPA Name") or "").strip()
            if given_name and S.norm(given_name) != S.norm(kpa.name):
                raise HTTPException(422, f"KPA Name does not match the KPA Library name for {kpa.code} (\"{kpa.name}\")")
            weight = values.get("Weightage")
            data = LineIn(cycle_id=fy.id, department_id=dept.id if dept else None, role_id=role.id, kpa_id=kpa.id,
                          target_description=str(values.get("Target Description") or "").strip()[:2000],
                          frequency=_pick(FREQUENCIES, values.get("Target Frequency"), "Target Frequency"),
                          target_type=_pick(TARGET_TYPES, values.get("Target Type"), "Target Type"),
                          target_value=(str(values.get("Target Value")).strip() if values.get("Target Value") not in (None, "") else "")[:200] or "-",
                          unit=(str(values["Unit of Measurement"]).strip()[:60] if values.get("Unit of Measurement") not in (None, "") else None),
                          weightage=str(weight if weight not in (None, "") else ""),
                          measurement_method=str(values.get("Measurement Method / Calculation Formula") or "").strip()[:2000],
                          evidence_requirement=_pick(EVIDENCE, values.get("Evidence Requirement"), "Evidence Requirement")
                          if values.get("Evidence Requirement") not in (None, "") else None,
                          effective_from=_cell_date(values.get("Effective From")), effective_to=_cell_date(values.get("Effective To")),
                          override_reason=str(values.get("Override Reason") or "").strip()[:1000] or None)
            if values.get("Target Value") in (None, ""):
                raise HTTPException(422, "Enter the target value")
            if data.effective_from is None:
                raise HTTPException(422, "Enter Effective From")
            key = (fy.id, dept.id if dept else ALL_DEPARTMENTS, role.id, kpa.id)
            if key in seen:
                raise HTTPException(409, f"Duplicate of row {seen[key]} in this file (same year, department, role and KPA)")
            seen[key] = number
            existing = S.exact_duplicate(db, a.org, fy.id, key[1], role.id, kpa.id)
            if existing and existing.status != "Draft":
                raise HTTPException(409, f"Already in the master with status {existing.status}; use Revise target on the screen")
            if dry_run:
                _, warnings = prepare(db, a, data, existing)
                check_override(a, warnings, data.override_reason)
            else:
                save_line(db, request if total == 1 else None, a, data, existing, via="upload")
            ok_count += 1
            status = "Valid" if dry_run else ("Updated" if existing else "Created")
        except HTTPException as exc:
            errors.append(str(exc.detail))
            err_count += 1
            status = "Error"
        except Exception as exc:  # a malformed cell must not stop the whole upload
            errors.append(getattr(exc, "errors", None) and "; ".join(e.get("msg", "") for e in exc.errors()) or "Invalid row")
            err_count += 1
            status = "Error"
        results.append({"row": number, "status": status, "errors": errors, "values": record})
    if total == 0:
        raise HTTPException(422, "The file has no data rows")
    up = RoleTargetUpload(organization_id=a.org, file_name=filename, total_rows=total, success_rows=ok_count, error_rows=err_count,
                          results=results, created_by=a.user.id)
    db.add(up)
    db.flush()
    S.audit(db, request, a, "upload.validated" if dry_run else "upload.imported", "upload", up.id, None,
            {"file": filename, "rows": total, "success": ok_count, "errors": err_count})
    msg = (f"{ok_count} row(s) valid, {err_count} with errors (nothing saved — validation only)" if dry_run
           else f"{ok_count} row(s) saved as draft, {err_count} row(s) with errors")
    return ok({"id": up.id, "total": total, "success": ok_count, "errors": err_count, "results": results, "dry_run": dry_run}, msg)


@router.get("/uploads")
def uploads(a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    return ok([{"id": u.id, "file_name": u.file_name, "total": u.total_rows, "success": u.success_rows, "errors": u.error_rows,
                "by": S.user_name(db, u.created_by), "at": iso(u.created_at)}
               for u in db.scalars(select(RoleTargetUpload).where(RoleTargetUpload.organization_id == a.org)
                                   .order_by(RoleTargetUpload.created_at.desc()).limit(50))])


@router.get("/uploads/{key}/report.xlsx")
def upload_report(key: str, errors_only: bool = True, a: S.Access = Depends(access), db=Depends(get_db, scope="function")):
    hr(a)
    up = db.get(RoleTargetUpload, key)
    if not up or up.organization_id != a.org:
        raise HTTPException(404, "Upload not found")
    rows = [[r["row"], r["status"], "; ".join(r["errors"])] + [r["values"].get(h) for h in TEMPLATE]
            for r in up.results if not errors_only or r["status"] == "Error"]
    return _xlsx("Upload results", ["Row", "Status", "Errors"] + TEMPLATE, rows, f"upload-errors-{up.file_name}")
