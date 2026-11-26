"""Role-Based Target Management (Role–KPA–Target Master).

* HR/Admin (company administrators, or a Users & Roles role with targets.rkt.manage) maintain
  master lines per Financial Year + Department (or All) + Role + KPA: Draft → Submitted →
  Approved → Active (activation needs the role's weightage to total 100%, or an authorised
  override) → Inactive.
* Employees holding the role inherit every active line: their KPA line gets the weightage, the
  approved annual target and the monthly targets (by frequency), all locked. They update actuals,
  remarks and evidence only.
* Employee-specific exceptions (recommended by the Reporting Manager, approved by HR/Admin)
  never change the master. Revisions of an active line are approved first and apply either to
  employees assigned after the revision date only, or to everyone currently mapped.
* Nothing is deleted. Each approved state is a version; every action is in role_target_audit."""
from __future__ import annotations

import difflib
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import or_, select

from app.db.base import utcnow
from app.models import (
    AnnualTarget, AnnualTargetHistory, AppraisalCycle, AppraisalPeriod, BusinessRole, Employee, EmployeeBusinessRole,
    EmployeeKpaPlan, KpaDefinition, MeasurementUnit, MonthlyPerformance, OrganizationNode, RoleKpaMapping, User,
)
from app.models.role_targets import (
    ALL_DEPARTMENTS, EVIDENCE, FREQUENCIES, TARGET_TYPES, EmployeeRoleTarget, EmployeeTargetException, RoleKpaTarget,
    RoleKpaTargetVersion, RoleTargetAudit, RoleTargetRevision,
)
from app.services import performance as perf

CODES = ["targets.rkt.manage", "targets.rkt.approve", "targets.rkt.override"]
CODE_LABELS = {
    "targets.rkt.manage": "Manage Role–KPA–Target Master, bulk upload, revisions and exceptions (HR)",
    "targets.rkt.approve": "Approve master lines, revisions and exceptions",
    "targets.rkt.override": "Authorised override (duplicates, weightage ≠ 100%, missing recommendation)",
}
LOCKED_MONTHLY = ("Submitted", "Resubmitted", "Under Review", "Approved", "Locked")
NUMERIC_TYPES = ("Number", "Percentage", "Amount")
MASTER_FIELDS = ("target_description", "frequency", "target_type", "target_value", "unit", "weightage", "measurement_method",
                 "evidence_requirement", "evidence_note", "effective_from", "effective_to")
SIMILARITY = 0.85


# ------------------------------------------------------------------ access
class Access:
    def __init__(self, db, user):
        self.db, self.user, self.org = db, user, user.organization_id
        self.super_admin = bool(user.is_super_admin)
        self.admin = self.super_admin or perf.is_admin(user)
        own = {p.permission.code for g in user.grants for p in g.role.permissions if p.permission.code.startswith("targets.rkt.")}
        self.codes = set(CODES) if self.admin else own

    @property
    def manage(self):
        return "targets.rkt.manage" in self.codes

    @property
    def approve(self):
        return "targets.rkt.approve" in self.codes

    @property
    def override(self):
        return "targets.rkt.override" in self.codes

    def need(self, right, message):
        if right not in self.codes:
            raise HTTPException(403, message)

    def is_manager_of(self, employee_id) -> bool:
        """Reporting Manager (or Department Head) of the employee, from the org chart — not merely an
        organisation-wide administrator."""
        if not employee_id or not self.user.employee_id or employee_id == self.user.employee_id:
            return False
        return employee_id in self.team_ids()

    def team_ids(self) -> set:
        cached = getattr(self, "_team", None)
        if cached is not None:
            return cached
        from app.core.permissions import derived_scopes
        from app.services.reporting import reports_filter
        ids: set = set()
        own = self.db.get(Employee, self.user.employee_id) if self.user.employee_id else None
        if own:
            try:
                derived = derived_scopes(self.user)
                if "reports" in derived:
                    ids |= set(self.db.scalars(select(Employee.id).where(Employee.organization_id == self.org, Employee.deleted_at.is_(None),
                                                                         reports_filter(self.db, self.user, own.id))))
                if "department" in derived and own.department_id:
                    ids |= set(self.db.scalars(select(Employee.id).where(Employee.organization_id == self.org, Employee.deleted_at.is_(None),
                                                                         Employee.department_id == own.department_id)))
            except Exception:  # never let a chart lookup break the page
                ids = set()
            ids.discard(own.id)
        self._team = ids
        return ids

    def role_label(self) -> str:
        if self.super_admin:
            return "Super Admin"
        names = sorted({g.role.name for g in self.user.grants})
        from app.core.permissions import derived_scopes
        derived = derived_scopes(self.user)
        if "reports" in derived:
            names.append("Reporting Manager")
        if "department" in derived:
            names.append("Department Head")
        return ", ".join(names)[:200] or "Employee"


def audit(db, request, a: Access, action, entity, entity_id=None, old=None, new=None, reason=None, line_id=None,
          employee_id=None, approval_ref=None):
    from fastapi.encoders import jsonable_encoder
    from app.services.audit import add
    db.add(RoleTargetAudit(organization_id=a.org, user_id=a.user.id, user_name=a.user.full_name, user_role=a.role_label(),
                           action=action, entity=entity, entity_id=entity_id, line_id=line_id, employee_id=employee_id,
                           old_value=jsonable_encoder(old), new_value=jsonable_encoder(new), reason=reason, approval_ref=approval_ref))
    if request is not None:
        payload = jsonable_encoder(new)
        if reason:
            payload = {**payload, "reason": reason} if isinstance(payload, dict) else {"value": payload, "reason": reason}
        add(db, request, a.org, a.user.id, "role_target." + action, "role_target_" + entity, entity_id, old, payload)


def approval_ref(prefix, key) -> str:
    return f"{prefix}-{utcnow():%Y%m%d}-{key[:6].upper()}"


# ------------------------------------------------------------------ helpers
def money(value) -> Decimal:
    try:
        d = Decimal(str(value).strip().rstrip("%"))
    except (InvalidOperation, ValueError):
        raise HTTPException(422, "Weightage must be a number between 0 and 100")
    if not d.is_finite() or d < 0 or d > 100 or d.as_tuple().exponent < -2:
        raise HTTPException(422, "Weightage must be between 0 and 100 with at most two decimals")
    return d


def fmt_weight(d) -> str:
    d = Decimal(d)
    return str(d.quantize(Decimal("1"))) if d == d.to_integral() else str(d.normalize())


def snapshot(line: RoleKpaTarget) -> dict:
    return {
        "cycle_id": line.cycle_id, "department_key": line.department_key, "role_id": line.role_id, "kpa_id": line.kpa_id,
        "kpa_code": line.kpa_code, "kpa_name": line.kpa_name, "kpa_category": line.kpa_category,
        "target_description": line.target_description, "frequency": line.frequency, "target_type": line.target_type,
        "target_value": line.target_value, "unit": line.unit, "weightage": fmt_weight(line.weightage),
        "measurement_method": line.measurement_method, "evidence_requirement": line.evidence_requirement,
        "evidence_note": line.evidence_note, "effective_from": line.effective_from.isoformat() if line.effective_from else None,
        "effective_to": line.effective_to.isoformat() if line.effective_to else None, "status": line.status,
        "revision_no": line.revision_no,
    }


def cycle_of(db, a: Access, cycle_id) -> AppraisalCycle:
    c = db.get(AppraisalCycle, cycle_id)
    if not c or c.organization_id != a.org:
        raise HTTPException(404, "Financial year not found")
    return c


def roles(db, org) -> list[BusinessRole]:
    """Roles created in Users & Roles (mirrored as SEC_ business roles)."""
    return list(db.scalars(select(BusinessRole).where(BusinessRole.organization_id == org, BusinessRole.is_active.is_(True),
                                                      BusinessRole.code.startswith("SEC_")).order_by(BusinessRole.name)))


def departments(db, org) -> list[OrganizationNode]:
    return list(db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == org, OrganizationNode.kind == "department",
                                                          OrganizationNode.is_active.is_(True)).order_by(OrganizationNode.name)))


def validate_values(target_type, target_value, measurement_method, frequency, evidence_requirement, effective_from, effective_to, cycle):
    if target_type not in TARGET_TYPES:
        raise HTTPException(422, f"Target type must be one of {', '.join(TARGET_TYPES)}")
    if frequency not in FREQUENCIES:
        raise HTTPException(422, f"Target frequency must be one of {', '.join(FREQUENCIES)}")
    if evidence_requirement not in EVIDENCE:
        raise HTTPException(422, f"Evidence requirement must be one of {', '.join(EVIDENCE)}")
    value = (target_value or "").strip()
    if not value:
        raise HTTPException(422, "Enter the target value")
    if target_type in NUMERIC_TYPES:
        try:
            n = Decimal(value.replace(",", "").rstrip("%"))
            if not n.is_finite() or abs(n) > Decimal("1e15"):
                raise ValueError()
        except (InvalidOperation, ValueError):
            raise HTTPException(422, f"A {target_type} target must be a number (e.g. 95 or 1250000)")
        if target_type == "Percentage" and not (0 <= n <= 1000):
            raise HTTPException(422, "A percentage target must be between 0 and 1000")
    if target_type == "Formula":
        check_formula(measurement_method)
    if effective_to and effective_to < effective_from:
        raise HTTPException(422, "Effective To cannot be before Effective From")
    if cycle and (effective_from > cycle.end_date or (effective_to and effective_to < cycle.start_date)):
        raise HTTPException(422, f"The effective dates must fall within the financial year {cycle.name} ({cycle.start_date} to {cycle.end_date})")


FORMULA_VARIABLES = {"actual": "actual", "target": "target", "previous": "previous", "plan": "plan", "baseline": "baseline"}


def check_formula(text):
    """A Formula target needs a calculation formula, e.g. [Actual] / [Target] * 100. Uses the safe formula parser."""
    if not (text or "").strip():
        raise HTTPException(422, "A Formula target needs the calculation formula in Measurement Method, e.g. [Actual] / [Target] * 100")
    from app.services.custom_formula import FormulaError, compile_formula
    try:
        compile_formula(text, FORMULA_VARIABLES)
    except FormulaError as exc:
        raise HTTPException(422, f"Calculation formula: {exc}. Use [Actual], [Target], [Previous], [Plan] or [Baseline].")


def norm(text) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def duplicate_warnings(db, org, cycle_id, role_id, department_key, kpa: KpaDefinition, description="", exclude_id=None) -> list[str]:
    """Exact duplicates are refused elsewhere; these are the warnings that need an override reason."""
    warnings = []
    others = list(db.scalars(select(RoleKpaTarget).where(
        RoleKpaTarget.organization_id == org, RoleKpaTarget.cycle_id == cycle_id, RoleKpaTarget.role_id == role_id,
        RoleKpaTarget.status != "Inactive", RoleKpaTarget.id != (exclude_id or ""))))
    names = {d.id: d.name for d in departments(db, org)}
    me = norm(kpa.name)
    for o in others:
        where = "All departments" if o.department_key == ALL_DEPARTMENTS else names.get(o.department_key, "another department")
        overlapping = o.department_key == department_key or ALL_DEPARTMENTS in (o.department_key, department_key)
        if o.kpa_id == kpa.id:
            if overlapping:
                warnings.append(f"KPA code {kpa.code} is already mapped to this role for {where} in the same financial year")
            continue
        if o.kpa_code.strip().lower() == kpa.code.strip().lower():
            warnings.append(f"Duplicate KPA code {kpa.code} ({o.kpa_name}) already mapped to this role ({where})")
        elif norm(o.kpa_name) == me:
            warnings.append(f"Duplicate KPA name: \"{o.kpa_name}\" ({o.kpa_code}) is already mapped to this role ({where})")
        else:
            ratio = difflib.SequenceMatcher(None, me, norm(o.kpa_name)).ratio()
            if ratio >= SIMILARITY:
                warnings.append(f"Similar KPA: \"{o.kpa_name}\" ({o.kpa_code}) is {round(ratio * 100)}% similar and already mapped ({where})")
            elif description and o.target_description and difflib.SequenceMatcher(None, norm(description), norm(o.target_description)).ratio() >= 0.92:
                warnings.append(f"Similar target description to \"{o.kpa_name}\" ({o.kpa_code}) already mapped ({where})")
    # Same KPA name under another code in the KPA Library.
    for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == org, KpaDefinition.is_active.is_(True),
                                                    KpaDefinition.id != kpa.id)):
        if norm(k.name) == me:
            warnings.append(f"The KPA Library has another KPA with the same name: {k.code} \"{k.name}\"")
    return list(dict.fromkeys(warnings))


def exact_duplicate(db, org, cycle_id, department_key, role_id, kpa_id, exclude_id=None):
    return db.scalar(select(RoleKpaTarget).where(
        RoleKpaTarget.organization_id == org, RoleKpaTarget.cycle_id == cycle_id, RoleKpaTarget.department_key == department_key,
        RoleKpaTarget.role_id == role_id, RoleKpaTarget.kpa_id == kpa_id, RoleKpaTarget.id != (exclude_id or "")))


def effective_lines(db, org, cycle_id, role_id, department_key, statuses=("Approved", "Active")) -> list[RoleKpaTarget]:
    """Lines an employee of this department would get: the department's own plus All-department lines."""
    keys = {ALL_DEPARTMENTS, department_key}
    return list(db.scalars(select(RoleKpaTarget).where(
        RoleKpaTarget.organization_id == org, RoleKpaTarget.cycle_id == cycle_id, RoleKpaTarget.role_id == role_id,
        RoleKpaTarget.department_key.in_(keys), RoleKpaTarget.status.in_(statuses)).order_by(RoleKpaTarget.kpa_code)))


def weightage_groups(db, org, cycle_id, role_id=None) -> list[dict]:
    """Weightage total per Role + Department group (department lines + All-department lines)."""
    q = select(RoleKpaTarget).where(RoleKpaTarget.organization_id == org, RoleKpaTarget.cycle_id == cycle_id,
                                    RoleKpaTarget.status != "Inactive")
    if role_id:
        q = q.where(RoleKpaTarget.role_id == role_id)
    lines = list(db.scalars(q))
    by_role: dict[str, list] = {}
    for line in lines:
        by_role.setdefault(line.role_id, []).append(line)
    names = {d.id: d.name for d in departments(db, org)}
    out = []
    for rid, items in by_role.items():
        keys = {l.department_key for l in items} or {ALL_DEPARTMENTS}
        for key in sorted(keys, key=lambda k: (k != ALL_DEPARTMENTS, names.get(k, k))):
            group = [l for l in items if l.department_key in (key, ALL_DEPARTMENTS)]
            total = sum((Decimal(l.weightage) for l in group), Decimal(0))
            states = {}
            for l in group:
                states[l.status] = states.get(l.status, 0) + 1
            out.append({"role_id": rid, "department_key": key,
                        "department": "All departments" if key == ALL_DEPARTMENTS else names.get(key, "Unknown department"),
                        "lines": len(group), "total": fmt_weight(total), "ok": total == Decimal(100), "statuses": states,
                        "incomplete": sum(1 for l in group if not (l.target_value or "").strip()),
                        "override": next((l.weightage_override for l in group if l.weightage_override), None)})
    return out


# ------------------------------------------------------------------ inheritance
def employee_department_key(employee) -> str:
    return employee.department_id or ALL_DEPARTMENTS


def master_kpas(db, org, role_id, employee, start, end) -> set | None:
    """KPA ids an employee in this role may get from the master, or None when the role has no
    active master lines at all (then the older role → KPA mapping applies unchanged)."""
    active = list(db.scalars(select(RoleKpaTarget).where(RoleKpaTarget.organization_id == org, RoleKpaTarget.role_id == role_id,
                                                         RoleKpaTarget.status == "Active")))
    if not active:
        return None
    key = employee_department_key(employee) if employee else ALL_DEPARTMENTS
    out = set()
    for line in active:
        if line.department_key not in (ALL_DEPARTMENTS, key):
            continue
        if line.effective_from <= (end or date.max) and (line.effective_to is None or line.effective_to >= start):
            out.add(line.kpa_id)
    return out


def _periods(db, cycle) -> list[AppraisalPeriod]:
    return list(db.scalars(select(AppraisalPeriod).where(AppraisalPeriod.cycle_id == cycle.id).order_by(AppraisalPeriod.start_date)))


def monthly_value(frequency, index, count, value):
    """Target for the index-th month (1-based) of the financial year."""
    if frequency == "Monthly":
        return value
    if frequency == "Quarterly":
        return value if index % 3 == 0 else None
    if frequency == "Half-Yearly":
        return value if index % 6 == 0 or index == count else None
    return value if index == count else None  # Annual: the last month


def write_targets(db, request, a: Access, plan, cycle, value, weightage, frequency, start=None, end=None, note=""):
    """Put the inherited (or exception) target on the employee's KPA line: weightage, approved annual
    target and locked monthly targets from `start`. Submitted / approved months are never changed."""
    old_weight = plan.weightage
    plan.weightage = fmt_weight(weightage)
    plan.updated_by = a.user.id
    t = db.scalar(select(AnnualTarget).where(AnnualTarget.employee_id == plan.employee_id, AnnualTarget.cycle_id == cycle.id,
                                             AnnualTarget.plan_id == plan.id))
    created = t is None
    if created:
        t = AnnualTarget(organization_id=a.org, employee_id=plan.employee_id, cycle_id=cycle.id, plan_id=plan.id, kpa_id=plan.kpa_id,
                         created_by=a.user.id)
        db.add(t)
    old = None if created else {"target": t.target, "remarks": t.remarks, "status": t.status}
    t.target = str(value)[:200]
    t.remarks = (f"{frequency} target. " + note).strip()[:2000]
    t.status, t.return_reason = "Approved", None
    t.decided_by, t.decided_at, t.updated_by = a.user.id, utcnow(), a.user.id
    db.flush()
    db.add(AnnualTargetHistory(target_id=t.id, action="role_master", old=old,
                               new={"target": t.target, "remarks": t.remarks, "status": t.status}, reason=note or None, actor_id=a.user.id))
    periods = _periods(db, cycle)
    changed = 0
    for i, period in enumerate(periods, start=1):
        if start and period.end_date < start:
            continue
        if end and period.start_date > end:
            continue
        if period.end_date < plan.effective_from or (plan.effective_to and period.start_date > plan.effective_to):
            continue
        target = monthly_value(frequency, i, len(periods), str(value))
        row = db.scalar(select(MonthlyPerformance).where(MonthlyPerformance.plan_id == plan.id, MonthlyPerformance.period_id == period.id))
        if row and row.workflow_status in LOCKED_MONTHLY:
            continue  # history is preserved
        if row is None:
            row = MonthlyPerformance(organization_id=a.org, employee_id=plan.employee_id, plan_id=plan.id, period_id=period.id,
                                     created_by=a.user.id)
            db.add(row)
        if row.target != target or not row.target_locked:
            row.target, row.target_locked, row.updated_by = target, True, a.user.id
            changed += 1
    db.flush()
    if old_weight != plan.weightage:
        perf.history(db, request, a.user, plan, "kpa.weightage_inherited", note or "Role–KPA–Target Master",
                     {"weightage": plan.weightage, "old": old_weight})
    return changed


def plans_for_line(db, org, line: RoleKpaTarget, cycle) -> list[tuple[EmployeeKpaPlan, Employee]]:
    """Current KPA lines of employees holding the role (in the line's department) that overlap the year."""
    q = (select(EmployeeKpaPlan, Employee)
         .join(EmployeeBusinessRole, EmployeeKpaPlan.assignment_id == EmployeeBusinessRole.id)
         .join(Employee, EmployeeKpaPlan.employee_id == Employee.id)
         .where(EmployeeKpaPlan.organization_id == org, EmployeeKpaPlan.kpa_id == line.kpa_id,
                EmployeeBusinessRole.role_id == line.role_id, Employee.deleted_at.is_(None),
                # Project Manager lines take their target from Project KPA Targets, not the role master.
                or_(EmployeeBusinessRole.source.is_(None), EmployeeBusinessRole.source != "pm"),
                Employee.status.in_(("Active", "Transferred")),
                EmployeeKpaPlan.effective_from <= cycle.end_date,
                or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= cycle.start_date)))
    if line.department_key != ALL_DEPARTMENTS:
        q = q.where(Employee.department_id == line.department_key)
    out = []
    for plan, emp in db.execute(q):
        # A department line wins over an All-department line for the same KPA.
        if line.department_key == ALL_DEPARTMENTS and emp.department_id and exact_duplicate(
                db, org, line.cycle_id, emp.department_id, line.role_id, line.kpa_id) is not None:
            specific = exact_duplicate(db, org, line.cycle_id, emp.department_id, line.role_id, line.kpa_id)
            if specific.status == "Active":
                continue
        out.append((plan, emp))
    return out


def inherit(db, request, a: Access, plan, employee, line: RoleKpaTarget, cycle) -> str:
    """Create the employee's inherited target once. Returns 'created', 'legacy' or 'exists'."""
    link = db.scalar(select(EmployeeRoleTarget).where(EmployeeRoleTarget.plan_id == plan.id, EmployeeRoleTarget.cycle_id == cycle.id))
    if link:
        return "exists"
    existing = db.scalar(select(AnnualTarget).where(AnnualTarget.employee_id == plan.employee_id, AnnualTarget.cycle_id == cycle.id,
                                                    AnnualTarget.plan_id == plan.id))
    if existing and existing.target and existing.target.strip() != line.target_value.strip():
        # A target entered for this employee before the master existed is kept as an approved exception.
        weight = Decimal(plan.weightage) if plan.weightage not in (None, "") else Decimal(line.weightage)
        exc = EmployeeTargetException(
            organization_id=a.org, employee_id=employee.id, employee_number=employee.employee_number,
            employee_name=employee.full_name or employee.employee_number, cycle_id=cycle.id, line_id=line.id, plan_id=plan.id,
            original_target=line.target_value, original_weightage=line.weightage, revised_target=existing.target[:200],
            revised_weightage=weight, effective_from=max(cycle.start_date, plan.effective_from), effective_to=None,
            reason="Target entered for this employee before the Role–KPA–Target Master; kept as it was",
            status="Approved", approved_by=a.user.id, approved_at=utcnow(), created_by=a.user.id, updated_by=a.user.id)
        db.add(exc)
        db.flush()
        exc.approval_ref = approval_ref("LEG", exc.id)
        db.add(EmployeeRoleTarget(organization_id=a.org, employee_id=employee.id, plan_id=plan.id, cycle_id=cycle.id, line_id=line.id,
                                  revision_no=line.revision_no, source="Legacy", exception_id=exc.id, target_value=exc.revised_target,
                                  weightage=weight, frequency=line.frequency, target_type=line.target_type, unit=line.unit,
                                  created_by=a.user.id, updated_by=a.user.id))
        audit(db, None, a, "exception.legacy_kept", "exception", exc.id, None,
              {"target": exc.revised_target, "kpa": line.kpa_code}, exc.reason, line.id, employee.id, exc.approval_ref)
        return "legacy"
    db.add(EmployeeRoleTarget(organization_id=a.org, employee_id=employee.id, plan_id=plan.id, cycle_id=cycle.id, line_id=line.id,
                              revision_no=line.revision_no, source="Role", target_value=line.target_value, weightage=line.weightage,
                              frequency=line.frequency, target_type=line.target_type, unit=line.unit,
                              created_by=a.user.id, updated_by=a.user.id))
    write_targets(db, request, a, plan, cycle, line.target_value, line.weightage, line.frequency,
                  start=max(line.effective_from, cycle.start_date), end=line.effective_to,
                  note=f"From Role–KPA–Target Master ({line.kpa_code}, version {line.revision_no})")
    audit(db, None, a, "employee.inherited", "employee_target", plan.id, None,
          {"kpa": line.kpa_code, "target": line.target_value, "weightage": fmt_weight(line.weightage), "revision": line.revision_no},
          None, line.id, employee.id)
    return "created"


def apply_line(db, request, a: Access, line: RoleKpaTarget) -> int:
    """Give an active line to every employee currently holding the role. Returns employees covered."""
    cycle = db.get(AppraisalCycle, line.cycle_id)
    n = 0
    for plan, emp in plans_for_line(db, a.org, line, cycle):
        if inherit(db, request, a, plan, emp, line, cycle) != "exists":
            n += 1
    return n


def apply_for_assignment(db, request, user, assignment):
    """Called after an employee's role assignment created KPA lines: inherit the active master targets."""
    employee = db.get(Employee, assignment.employee_id)
    if not employee:
        return
    lines = list(db.scalars(select(RoleKpaTarget).where(RoleKpaTarget.organization_id == user.organization_id,
                                                        RoleKpaTarget.role_id == assignment.role_id, RoleKpaTarget.status == "Active",
                                                        RoleKpaTarget.department_key.in_((ALL_DEPARTMENTS, employee_department_key(employee))))))
    if not lines:
        return
    a = Access(db, user)
    plans = {p.kpa_id: p for p in db.scalars(select(EmployeeKpaPlan).where(EmployeeKpaPlan.assignment_id == assignment.id))}
    by_kpa: dict[tuple, RoleKpaTarget] = {}
    for line in lines:  # a department line wins over an All-department line
        k = (line.cycle_id, line.kpa_id)
        if k not in by_kpa or line.department_key != ALL_DEPARTMENTS:
            by_kpa[k] = line
    for (cycle_id, kpa_id), line in by_kpa.items():
        plan = plans.get(kpa_id)
        cycle = db.get(AppraisalCycle, cycle_id)
        if plan and cycle and plan.effective_from <= cycle.end_date and (plan.effective_to is None or plan.effective_to >= cycle.start_date):
            inherit(db, request, a, plan, employee, line, cycle)


def ensure_role_mapping(db, request, user, line: RoleKpaTarget):
    """The employee KPA lines are created from the role → KPA mapping; make sure it exists."""
    mapping = db.scalar(select(RoleKpaMapping).where(RoleKpaMapping.role_id == line.role_id, RoleKpaMapping.kpa_id == line.kpa_id))
    if mapping is None:
        mapping = RoleKpaMapping(organization_id=user.organization_id, role_id=line.role_id, kpa_id=line.kpa_id, is_active=True,
                                 created_by=user.id, updated_by=user.id)
        db.add(mapping)
        db.flush()
        from app.services.audit import record
        record(db, request, user, "performance.master.create", mapping, None, {"role_id": line.role_id, "kpa_id": line.kpa_id,
                                                                              "source": "Role–KPA–Target Master"})
    elif not mapping.is_active:
        mapping.is_active, mapping.updated_by = True, user.id
        db.flush()
    # Create the KPA line for every current holder of the role (they then inherit the target),
    # from the line's Effective From date (or the holder's own start, if later).
    resync_role(db, request, user, line.role_id, line.effective_from)


def resync_role(db, request, user, role_id, starts=None):
    today = perf.today(db, user)
    for assignment in db.scalars(select(EmployeeBusinessRole).where(
            EmployeeBusinessRole.organization_id == user.organization_id, EmployeeBusinessRole.role_id == role_id,
            or_(EmployeeBusinessRole.effective_to.is_(None), EmployeeBusinessRole.effective_to >= today))):
        perf.sync_assignment(db, request, user, assignment, starts or today)


def master_managed(db, plan_id, cycle_id=None) -> EmployeeRoleTarget | None:
    q = select(EmployeeRoleTarget).where(EmployeeRoleTarget.plan_id == plan_id)
    if cycle_id:
        q = q.where(EmployeeRoleTarget.cycle_id == cycle_id)
    return db.scalar(q.limit(1))


MANAGED_MESSAGE = ("This KPA's target and weightage come from the Role–KPA–Target Master and cannot be changed here. "
                   "Raise an employee-specific target exception instead.")


PROJECT_MANAGED_MESSAGE = ("This project KPA's target and weightage come from Project KPA Targets (Target Management) "
                           "and cannot be changed here.")


def refuse_if_managed(db, plan_id, cycle_id=None):
    if master_managed(db, plan_id, cycle_id):
        raise HTTPException(409, MANAGED_MESSAGE)
    from app.services.project_kpa import managed_plan
    if managed_plan(db, plan_id, cycle_id):
        raise HTTPException(409, PROJECT_MANAGED_MESSAGE)


def user_name(db, key):
    u = db.get(User, key) if key else None
    return u.full_name if u else None


def unit_name(db, kpa) -> str:
    unit = db.get(MeasurementUnit, kpa.unit_id) if kpa.unit_id else None
    return unit.name if unit else ""
