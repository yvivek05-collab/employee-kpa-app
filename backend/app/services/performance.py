from datetime import date, datetime, timedelta
import calendar
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, or_, func
from app.models import (
    Organization,
    Employee,
    BusinessRole,
    MeasurementUnit,
    KpaDefinition,
    RoleKpaMapping,
    EmployeeBusinessRole,
    EmployeeKpaPlan,
    MonthlyPerformance,
    PerformanceHistory,
    PerformanceEvidence,
    AppraisalCycle,
    AppraisalPeriod,
    Project,
)
from app.core.permissions import scopes
from app.services.foundation import scoped, version_check
from app.services.projects import overlaps, active_employee
from app.repositories.foundation import serialize
from app.services.audit import record


def is_admin(user):
    return "organization" in scopes(user, "performance.manage")


def admin(user):
    if not is_admin(user):
        raise HTTPException(403, "System administrator access is required")
    return user


def today(db, user):
    return datetime.now(
        ZoneInfo(db.get(Organization, user.organization_id).timezone)
    ).date()


def owned_filter(model, user):
    condition = model.organization_id == user.organization_id
    if not is_admin(user):
        condition = condition & (
            model.employee_id == (user.employee_id or "no-employee")
        )
    return condition


def owned(db, model, key, user):
    row = db.scalar(select(model).where(model.id == key, owned_filter(model, user)))
    if not row:
        raise HTTPException(404, "Record not found")
    return row


def lock(db, user):
    db.scalar(
        select(Organization)
        .where(Organization.id == user.organization_id)
        .with_for_update()
    )


def history(db, request, user, plan, action, reason, snapshot):
    db.add(
        PerformanceHistory(
            organization_id=user.organization_id,
            employee_id=plan.employee_id,
            plan_id=plan.id,
            action=action,
            reason=reason,
            snapshot=snapshot,
            created_by=user.id,
            updated_by=user.id,
        )
    )
    record(
        db, request, user, action, plan, new={"reason": reason, "snapshot": snapshot}
    )


def plan_kpa_name(db, kpa, project_id):
    """Employee KPA title: a KPA held for a specific project carries the project name, e.g.
    "% achievement of annual capex plan (Rebuilding of COB#2)"."""
    name = kpa.name if kpa.is_active else kpa.name[:140] + " [Deleted]"
    # A one-project Project-Manager KPA already names its project ("… (Caster-IV)"): no second suffix.
    if project_id and getattr(kpa, "assign_to_pm", False) and getattr(kpa, "pm_scope", "") == "selected" and kpa.name.rstrip().endswith(")"):
        return name[:160]
    if project_id:
        from app.models import Project
        project = db.get(Project, project_id)
        if project:
            suffix = f" ({project.name})"[:80]
            name = name[: 160 - len(suffix)] + suffix
    return name[:160]


def sync_assignment(db, request, user, assignment, starts=None):
    if assignment.source == "pm":
        return  # Project Manager lines are managed by services/project_kpa.py
    role = db.get(BusinessRole, assignment.role_id)
    if not role.is_active:
        return
    definitions = db.scalars(
        select(KpaDefinition)
        .join(RoleKpaMapping, RoleKpaMapping.kpa_id == KpaDefinition.id)
        .where(
            RoleKpaMapping.role_id == assignment.role_id,
            RoleKpaMapping.is_active.is_(True),
            KpaDefinition.is_active.is_(True),
        )
    ).all()
    from app.models import ProjectKpaMapping

    project_mappings = db.scalars(
        select(ProjectKpaMapping).where(
            ProjectKpaMapping.organization_id == user.organization_id,
            ProjectKpaMapping.role_id == assignment.role_id,
        )
    ).all()
    mapped_ids = {m.kpa_id for m in project_mappings}
    applicable_ids = {
        m.kpa_id
        for m in project_mappings
        if m.project_id == assignment.project_id and m.is_active
    }
    if assignment.project_id and project_mappings:
        definitions = [k for k in definitions if k.id in applicable_ids]
    else:
        definitions = [k for k in definitions if k.id not in mapped_ids]
    # Project-wise KPAs exist only per assigned project; general KPAs only once, without a project
    # (unless a project KPA mapping explicitly places them in that project).
    if assignment.project_id:
        definitions = [k for k in definitions if k.project_wise or k.id in applicable_ids]
    else:
        definitions = [k for k in definitions if not k.project_wise]
    # KPAs assigned to Project Managers reach the manager of each project (Project Monitoring), not
    # the holders of the role; existing lines are kept as history.
    definitions = [k for k in definitions if not k.assign_to_pm]
    # Role-Based Target Management: once the role has active Role–KPA–Target Master lines, the
    # employee gets exactly the KPAs mapped there for their department (services/role_targets.py).
    from app.services import role_targets
    employee = db.get(Employee, assignment.employee_id)
    allowed = role_targets.master_kpas(db, user.organization_id, assignment.role_id, employee,
                                       starts or assignment.effective_from, assignment.effective_to)
    if allowed is not None:
        definitions = [k for k in definitions if k.id in allowed]
    for kpa in definitions:
        existing = db.scalar(
            select(EmployeeKpaPlan).where(
                EmployeeKpaPlan.assignment_id == assignment.id,
                EmployeeKpaPlan.kpa_id == kpa.id,
            )
        )
        if existing:
            continue
        peers = db.execute(
            select(EmployeeKpaPlan, EmployeeBusinessRole)
            .join(
                EmployeeBusinessRole,
                EmployeeKpaPlan.assignment_id == EmployeeBusinessRole.id,
            )
            .where(
                EmployeeKpaPlan.organization_id == user.organization_id,
                EmployeeKpaPlan.employee_id == assignment.employee_id,
                EmployeeKpaPlan.kpa_id == kpa.id,
                EmployeeBusinessRole.project_id == assignment.project_id,
            )
        ).all()
        # One line per KPA: skip only when another role the employee still holds already gives this KPA.
        # A line of a role that was removed (assignment ended, e.g. today) is history and must not block the
        # same KPA under the employee's new role (2026-11-21: shared KPAs went missing after a role change).
        current_day = today(db, user)
        if any(
            overlaps(
                p.effective_from,
                p.effective_to,
                assignment.effective_from,
                assignment.effective_to,
            )
            and (a.effective_to is None or a.effective_to > current_day)
            for p, a in peers
        ):
            continue
        start = (
            max(assignment.effective_from, starts)
            if starts
            else assignment.effective_from
        )
        if assignment.effective_to and start > assignment.effective_to:
            continue
        unit = db.get(MeasurementUnit, kpa.unit_id)
        if not unit.is_active:
            continue
        plan = EmployeeKpaPlan(
            organization_id=user.organization_id,
            employee_id=assignment.employee_id,
            assignment_id=assignment.id,
            kpa_id=kpa.id,
            kpa_code=kpa.code,
            kpa_name=plan_kpa_name(db, kpa, assignment.project_id),
            kpa_description=kpa.description or kpa.name,
            unit_name=unit.name,
            value_type=(kpa.validation_rules or {}).get("data_type", unit.value_type),
            aggregation=kpa.aggregation_method or unit.aggregation,
            evidence_required=kpa.evidence_required,
            validation_rules=kpa.validation_rules,
            effective_from=start,
            effective_to=assignment.effective_to,
            created_by=user.id,
            updated_by=user.id,
        )
        db.add(plan)
        db.flush()
        history(
            db,
            request,
            user,
            plan,
            "kpa.auto_assigned",
            "Generated from business role mapping",
            serialize(plan),
        )
    # Inherit the active master targets, weightages and monthly targets for the new KPA lines.
    role_targets.apply_for_assignment(db, request, user, assignment)


import contextvars

_deferred = contextvars.ContextVar("kpa_deferred_sync", default=None)


class deferred_sync:
    """Batch KPA saves (upload, bulk modify): instead of re-syncing every employee after each KPA, collect what
    changed and sync each affected assignment / account / Project Manager link once at the end. Without this a
    263-KPA upload held the company lock for minutes and every other page (even sign-in refresh) waited."""

    def __init__(self, db, request, user):
        self.db, self.request, self.user = db, request, user

    def __enter__(self):
        self.token = _deferred.set({"all": False, "roles": set(), "accounts": set(), "pm": False})
        return self

    def __exit__(self, exc_type, exc, tb):
        state = _deferred.get()
        _deferred.reset(self.token)
        if exc_type is None:
            run_deferred(self.db, self.request, self.user, state)
        return False


def deferred_state():
    return _deferred.get()


def run_deferred(db, request, user, state):
    from app.models import User
    day = today(db, user)
    if state["all"] or state["roles"]:
        q = select(EmployeeBusinessRole).where(
            EmployeeBusinessRole.organization_id == user.organization_id,
            or_(EmployeeBusinessRole.effective_to.is_(None), EmployeeBusinessRole.effective_to >= day))
        if not state["all"]:
            q = q.where(EmployeeBusinessRole.role_id.in_(list(state["roles"])))
        for assignment in list(db.scalars(q)):
            sync_assignment(db, request, user, assignment, day)
    if state["accounts"]:
        from app.services.kpa_library import sync_account
        for account_id in state["accounts"]:
            account = db.get(User, account_id)
            if account:
                sync_account(db, request, user, account)
    if state["pm"]:
        from app.services import project_kpa
        project_kpa.sync(db, request, user)


def save_master(db, request, user, model, data, key=None):
    admin(user)
    lock(db, user)
    row = (
        scoped(db, model, key, user)
        if key
        else model(organization_id=user.organization_id, created_by=user.id)
    )
    before = serialize(row) if key else None
    if key:
        version_check(row, data.version)
    if model == KpaDefinition:
        unit = scoped(db, MeasurementUnit, data.unit_id, user)
        if not unit.is_active:
            raise HTTPException(422, "Choose an active unit")
    if model == RoleKpaMapping:
        role = scoped(db, BusinessRole, data.role_id, user)
        kpa = scoped(db, KpaDefinition, data.kpa_id, user)
        if key and (row.role_id != data.role_id or row.kpa_id != data.kpa_id):
            raise HTTPException(
                422,
                "Deactivate this mapping and create a new mapping to change role or KPA",
            )
        if data.is_active and (not role.is_active or not kpa.is_active):
            raise HTTPException(422, "Choose an active role and KPA")
    for field, value in data.model_dump(exclude={"version"}).items():
        setattr(row, field, value)
    row.updated_by = user.id
    db.add(row)
    db.flush()
    record(
        db,
        request,
        user,
        "performance.master.update" if key else "performance.master.create",
        row,
        before,
        serialize(row),
    )
    if model == KpaDefinition:
        for plan in db.scalars(select(EmployeeKpaPlan).where(EmployeeKpaPlan.organization_id==user.organization_id,EmployeeKpaPlan.kpa_id==row.id)):
            assignment = db.get(EmployeeBusinessRole, plan.assignment_id)
            name = plan_kpa_name(db, row, assignment.project_id if assignment else None)
            if plan.kpa_code != row.code or plan.unit_name != unit.name or plan.value_type != unit.value_type or plan.kpa_name != name or plan.kpa_description != (row.description or row.name) or plan.evidence_required != row.evidence_required:
                old = serialize(plan)
                plan.kpa_code = row.code
                plan.unit_name = unit.name
                plan.value_type = unit.value_type
                plan.aggregation = row.aggregation_method or unit.aggregation
                plan.kpa_name = name
                plan.kpa_description = row.description or row.name
                plan.evidence_required = row.evidence_required
                plan.updated_by = user.id
                db.flush()
                record(db,request,user,'kpa.link.updated',plan,old,serialize(plan))
    if model in (RoleKpaMapping, BusinessRole, KpaDefinition) and row.is_active:
        pending = _deferred.get()
        if pending is not None:  # batch save: the employees are synced once, at the end (deferred_sync)
            if model == RoleKpaMapping:
                pending["roles"].add(row.role_id)
            elif model == BusinessRole:
                pending["roles"].add(row.id)
            else:
                pending["all"] = True
            return row
        assignments = select(EmployeeBusinessRole).where(
            EmployeeBusinessRole.organization_id == user.organization_id,
            or_(
                EmployeeBusinessRole.effective_to.is_(None),
                EmployeeBusinessRole.effective_to >= today(db, user),
            ),
        )
        if model == RoleKpaMapping:
            assignments = assignments.where(EmployeeBusinessRole.role_id == row.role_id)
        elif model == BusinessRole:
            assignments = assignments.where(EmployeeBusinessRole.role_id == row.id)
        for assignment in db.scalars(assignments):
            sync_assignment(db, request, user, assignment, today(db, user))
    return row


def assign_role(db, request, user, data, key=None):
    admin(user)
    lock(db, user)
    active_employee(db, user, data.employee_id)
    role = scoped(db, BusinessRole, data.role_id, user)
    if not role.is_active:
        raise HTTPException(422, "Choose an active business role")
    if data.project_id:
        project = scoped(db, Project, data.project_id, user)
        if not project.is_active:
            raise HTTPException(422, "Choose an active project")
    row = (
        scoped(db, EmployeeBusinessRole, key, user)
        if key
        else EmployeeBusinessRole(
            organization_id=user.organization_id, created_by=user.id
        )
    )
    if key:
        version_check(row, data.version)
        if any(
            getattr(row, f) != getattr(data, f)
            for f in ["employee_id", "role_id", "project_id", "effective_from"]
        ):
            raise HTTPException(
                422,
                "Only the end date can change. Create a new dated assignment to transfer a role or project",
            )
    duplicates = db.scalars(
        select(EmployeeBusinessRole).where(
            EmployeeBusinessRole.organization_id == user.organization_id,
            EmployeeBusinessRole.employee_id == data.employee_id,
            EmployeeBusinessRole.role_id == data.role_id,
            EmployeeBusinessRole.project_id == data.project_id,
        )
    ).all()
    if any(
        r.id != key
        and overlaps(
            r.effective_from, r.effective_to, data.effective_from, data.effective_to
        )
        for r in duplicates
    ):
        raise HTTPException(409, "Overlapping assignment of this role and project")
    if key and data.effective_to:
        used = db.scalar(
            select(func.count())
            .select_from(MonthlyPerformance)
            .join(EmployeeKpaPlan, MonthlyPerformance.plan_id == EmployeeKpaPlan.id)
            .join(AppraisalPeriod, MonthlyPerformance.period_id == AppraisalPeriod.id)
            .where(
                EmployeeKpaPlan.assignment_id == key,
                AppraisalPeriod.start_date > data.effective_to,
            )
        )
        if used:
            raise HTTPException(
                409, "End date would exclude recorded monthly performance"
            )
        if db.scalar(
            select(EmployeeKpaPlan.id).where(
                EmployeeKpaPlan.assignment_id == key,
                EmployeeKpaPlan.effective_from > data.effective_to,
            )
        ):
            raise HTTPException(409, "End date would precede an existing KPA plan")
    for field, value in data.model_dump(exclude={"version", "reason"}).items():
        setattr(row, field, value)
    row.updated_by = user.id
    db.add(row)
    db.flush()
    if key:
        for plan in db.scalars(
            select(EmployeeKpaPlan).where(EmployeeKpaPlan.assignment_id == key)
        ):
            plan.effective_to = data.effective_to
            history(
                db,
                request,
                user,
                plan,
                "kpa.role_dates_changed",
                data.reason,
                serialize(row),
            )
    sync_assignment(db, request, user, row)
    record(
        db,
        request,
        user,
        "performance.role_assigned",
        row,
        new={"assignment": serialize(row), "reason": data.reason},
    )
    return row


def validate_value(plan, value):
    rules = plan.validation_rules or {}
    if plan.aggregation == "Ratio" or plan.value_type == "Ratio":
        try:
            numerator, denominator = (Decimal(v) for v in value.split("/"))
            if (
                not numerator.is_finite()
                or not denominator.is_finite()
                or denominator <= 0
            ):
                raise ValueError()
        except (InvalidOperation, ValueError):
            raise HTTPException(
                422,
                "Ratio values use numerator/denominator with a positive denominator",
            )
        return
    if plan.value_type in ("Number", "Percentage", "Money", "Days"):
        try:
            number = Decimal(value)
            if (
                not number.is_finite()
                or abs(number) > Decimal("1e15")
                or number.as_tuple().exponent < -6
            ):
                raise ValueError()
            if rules.get("minimum") is not None and number < Decimal(
                str(rules["minimum"])
            ):
                raise ValueError()
            if rules.get("maximum") is not None and number > Decimal(
                str(rules["maximum"])
            ):
                raise ValueError()
        except (InvalidOperation, ValueError):
            raise HTTPException(
                422,
                "Enter a finite number up to 15 digits with at most 6 decimal places",
            )
    elif plan.value_type == "Date":
        try:
            date.fromisoformat(value)
        except ValueError:
            raise HTTPException(422, "Use an ISO date: YYYY-MM-DD")
    elif plan.value_type in ("Yes/No", "Boolean") and value not in ("Yes", "No"):
        raise HTTPException(422, "Enter Yes or No")


def monthly_context(db, user, plan_id, period_id, writing=False):
    plan = owned(db, EmployeeKpaPlan, plan_id, user)
    period = db.get(AppraisalPeriod, period_id)
    cycle = db.get(AppraisalCycle, period.cycle_id) if period else None
    if not cycle or cycle.organization_id != user.organization_id:
        raise HTTPException(404, "Period not found")
    if not overlaps(
        plan.effective_from, plan.effective_to, period.start_date, period.end_date
    ):
        raise HTTPException(422, "Month is outside the KPA assignment dates")
    if writing:
        active_employee(db, user, plan.employee_id)
        if cycle.status in ("Closed", "Archived"):
            raise HTTPException(409, "This appraisal cycle is closed")
    return plan, period, cycle


def actual_edit_deadline(period):
    end = period.end_date
    return end.replace(day=calendar.monthrange(end.year, end.month)[1]) + timedelta(
        days=5
    )


def can_edit_actual(db, user, row, period, cycle):
    return is_admin(user) or (
        row.employee_id == user.employee_id
        and cycle.status == "Open"
        and period.start_date <= today(db, user) <= actual_edit_deadline(period)
    )


def reopen_saved_entry(db, request, user, row, period, cycle):
    if not can_edit_actual(db, user, row, period, cycle):
        raise HTTPException(
            409,
            "The month-end + 5 day editing window is closed; only Admin can make changes",
        )
    if row.workflow_status in (
        "Submitted",
        "Resubmitted",
        "Under Review",
        "Approved",
        "Locked",
    ):
        from app.models import WorkflowEvent

        before = row.workflow_status
        snapshot = serialize(row)
        row.workflow_status = "Draft"
        row.updated_by = user.id
        db.add(
            WorkflowEvent(
                organization_id=user.organization_id,
                employee_id=row.employee_id,
                monthly_id=row.id,
                from_status=before,
                to_status="Draft",
                remarks="Saved entry reopened for correction",
                snapshot=snapshot,
                created_by=user.id,
                updated_by=user.id,
            )
        )
        history(
            db,
            request,
            user,
            db.get(EmployeeKpaPlan, row.plan_id),
            "kpa.correction_opened",
            "Saved entry reopened for correction",
            snapshot,
        )


def save_monthly(
    db, request, user, data, actual=False, importing=False, correction=False
):
    if not actual:
        admin(user)
    lock(db, user)
    plan, period, cycle = monthly_context(
        db, user, data.plan_id, data.period_id, not (correction and is_admin(user))
    )
    require_active_kpa(db, plan)
    if not actual:
        from app.services import role_targets
        role_targets.refuse_if_managed(db, plan.id, cycle.id)
    if actual and not is_admin(user):
        if cycle.status != "Open":
            raise HTTPException(409, "Appraisal cycle is not open")
        day = today(db, user)
        if day < period.start_date or day > actual_edit_deadline(period):
            raise HTTPException(409, "This month is not open for achievement updates")
    validate_value(plan, data.value)
    row = db.scalar(
        select(MonthlyPerformance).where(
            MonthlyPerformance.plan_id == plan.id,
            MonthlyPerformance.period_id == period.id,
        )
    )
    if row and not importing:
        version_check(row, data.version)
    if row and actual and correction:
        reopen_saved_entry(db, request, user, row, period, cycle)
    if row and row.workflow_status in (
        "Submitted",
        "Resubmitted",
        "Under Review",
        "Approved",
        "Locked",
    ):
        raise HTTPException(
            409,
            "Submitted or approved records cannot be edited; request a return for correction",
        )
    if row and not actual and row.target_locked:
        raise HTTPException(409, "Approved target is locked")
    if not row:
        if actual:
            raise HTTPException(
                409, "An administrator must set the monthly target first"
            )
        row = MonthlyPerformance(
            organization_id=user.organization_id,
            employee_id=plan.employee_id,
            plan_id=plan.id,
            period_id=period.id,
            created_by=user.id,
        )
    if actual:
        row.actual = data.value
        row.remarks = data.remarks
        row.variance_reason = data.variance_reason
        row.calculation_details = data.calculation_details
        if row.workflow_status != "Returned":
            row.workflow_status = "Draft"
    else:
        row.target = data.value
    row.updated_by = user.id
    db.add(row)
    db.flush()
    history(
        db,
        request,
        user,
        plan,
        "kpa.actual_updated" if actual else "kpa.target_updated",
        data.reason,
        serialize(row),
    )
    return row


def plan_rows(db, user, employee_ids=None):
    result = []
    for plan, assignment, employee, role, project in db.execute(
        select(EmployeeKpaPlan, EmployeeBusinessRole, Employee, BusinessRole, Project)
        .join(
            EmployeeBusinessRole,
            EmployeeKpaPlan.assignment_id == EmployeeBusinessRole.id,
        )
        .join(Employee, EmployeeKpaPlan.employee_id == Employee.id)
        .join(BusinessRole, EmployeeBusinessRole.role_id == BusinessRole.id)
        .outerjoin(Project, EmployeeBusinessRole.project_id == Project.id)
        .where(
            owned_filter(EmployeeKpaPlan, user)
            if employee_ids is None
            else (
                (EmployeeKpaPlan.organization_id == user.organization_id)
                & EmployeeKpaPlan.employee_id.in_(employee_ids)
            )
        )
        .order_by(Employee.employee_number, EmployeeKpaPlan.kpa_code)
    ):
        r = serialize(plan)
        r.update(
            name=f"{employee.employee_number} | {plan.kpa_code} | {role.name}"
            + (f" | {project.name}" if project else ""),
            employee_name=employee.full_name or employee.employee_number,
            employee_number=employee.employee_number,
            department_id=employee.department_id,
            role_id=role.id,
            role_name=role.name,
            project_id=assignment.project_id,
            project_name=project.name if project else None,
        )
        result.append(r)
    return result


def monthly_rows(db, user):
    plans = {p["id"]: p for p in plan_rows(db, user)}
    counts = dict(
        db.execute(
            select(PerformanceEvidence.monthly_id, func.count())
            .where(owned_filter(PerformanceEvidence, user))
            .group_by(PerformanceEvidence.monthly_id)
        ).all()
    )
    result = []
    for row, period, cycle in db.execute(
        select(MonthlyPerformance, AppraisalPeriod, AppraisalCycle)
        .join(AppraisalPeriod, MonthlyPerformance.period_id == AppraisalPeriod.id)
        .join(AppraisalCycle, AppraisalPeriod.cycle_id == AppraisalCycle.id)
        .where(owned_filter(MonthlyPerformance, user))
        .order_by(AppraisalPeriod.start_date)
    ):
        plan = plans[row.plan_id]
        r = {**plan, **serialize(row)}
        r.update(
            cycle_id=cycle.id,
            cycle_name=cycle.name,
            month=str(period.start_date),
            evidence_count=counts.get(row.id, 0),
            missing_evidence=bool(
                __import__("app.services.evidence_rules", fromlist=["required_mode"]).required_mode(db, user, plan["evidence_required"]) and not counts.get(row.id, 0)
            ),
            status=row.workflow_status,
        )
        result.append(r)
    return result


def annual_rows(db, user):
    groups = {}
    for r in monthly_rows(db, user):
        groups.setdefault((r["plan_id"], r["cycle_id"]), []).append(r)
    result = []
    for (plan_id, cycle_id), months in groups.items():
        first = months[0]

        def aggregate(key):
            # Shared aggregation returns None for non-numeric values (Text, Date,
            # Yes/No) instead of raising on Decimal conversion.
            from app.services.workflow import aggregate as configured_aggregate

            return configured_aggregate(months, key, first["aggregation"])

        result.append(
            {
                **first,
                "id": plan_id + ":" + cycle_id,
                "annual_target": aggregate("target"),
                "annual_actual": aggregate("actual"),
                "months_targeted": len(months),
                "months_updated": sum(m["actual"] is not None for m in months),
                "evidence_count": sum(m["evidence_count"] for m in months),
                "missing_evidence_months": sum(m["missing_evidence"] for m in months),
                "months": months,
            }
        )
    return result


def require_active_kpa(db, plan):
    kpa=db.get(KpaDefinition,plan.kpa_id)
    if not kpa or not kpa.is_active:
        raise HTTPException(409,'This KPA has been deleted or deactivated; further updates are not allowed')
