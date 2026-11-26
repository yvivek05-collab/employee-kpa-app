"""Scoped review workflow and project consolidation; employee contributions stay separate."""

from datetime import date
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException
from sqlalchemy import select, or_, and_
from sqlalchemy.orm import defer
from app.models import (
    Employee,
    EmployeeKpaPlan,
    EmployeeBusinessRole,
    MonthlyPerformance,
    PerformanceEvidence,
    AppraisalPeriod,
    AppraisalCycle,
    Project,
    ProjectAssignment,
    KpaDefinition,
    MeasurementUnit,
    ProjectKpaMapping,
    WorkflowEvent,
    ProjectActual,
    FormalReview,
    EvidencePolicy,
)
from app.core.permissions import scopes, employee_filter
from app.services import performance as perf
from app.services.foundation import scoped, version_check
from app.services.reporting import reports_filter
from app.services.audit import record
from app.repositories.foundation import serialize

APPROVED = ("Approved", "Locked")
PENDING = ("Submitted", "Resubmitted", "Under Review")


def can_review(db, user, employee_id):
    if employee_id == user.employee_id:
        return False
    access = scopes(user, "performance.approve")
    if not access:
        return False
    query = select(Employee).where(
        Employee.id == employee_id, Employee.organization_id == user.organization_id
    )
    if "organization" in access:
        return bool(db.scalar(query))
    own = db.get(Employee, user.employee_id) if user.employee_id else None
    if not own:
        return False
    conditions = []
    if "reports" in access:
        conditions.append(reports_filter(db, user, own.id))
    if "department" in access and own.department_id:
        conditions.append(Employee.department_id == own.department_id)
    return bool(conditions and db.scalar(query.where(or_(*conditions))))


def reviewable_ids(db, user):
    """Employee ids the user may review; the set form of can_review for bulk listings."""
    access = scopes(user, "performance.approve")
    if not access:
        return set()
    query = select(Employee.id).where(Employee.organization_id == user.organization_id)
    if "organization" in access:
        ids = set(db.scalars(query))
    else:
        own = db.get(Employee, user.employee_id) if user.employee_id else None
        conditions = []
        if own and "reports" in access:
            conditions.append(reports_filter(db, user, own.id))
        if own and "department" in access and own.department_id:
            conditions.append(Employee.department_id == own.department_id)
        ids = set(db.scalars(query.where(or_(*conditions)))) if conditions else set()
    ids.discard(user.employee_id)
    return ids


def visible_employee_ids(db, user):
    if perf.is_admin(user):
        return set(
            db.scalars(
                select(Employee.id).where(
                    Employee.organization_id == user.organization_id
                )
            )
        )
    ids = {user.employee_id} if user.employee_id else set()
    for permission in ("performance.view", "performance.approve"):
        access = scopes(user, permission)
        if "organization" in access:
            ids.update(
                db.scalars(
                    select(Employee.id).where(
                        Employee.organization_id == user.organization_id
                    )
                )
            )
        own = db.get(Employee, user.employee_id) if user.employee_id else None
        if own:
            if "department" in access and own.department_id:
                ids.update(
                    db.scalars(
                        select(Employee.id).where(
                            Employee.organization_id == user.organization_id,
                            Employee.department_id == own.department_id,
                        )
                    )
                )
            if "reports" in access:
                ids.update(
                    db.scalars(
                        select(Employee.id).where(
                            Employee.organization_id == user.organization_id,
                            reports_filter(db, user, own.id),
                        )
                    )
                )
    if scopes(user, "performance.view") and user.employee_id:
        day = perf.today(db, user)
        managed = db.scalars(
            select(Project.id).where(
                Project.organization_id == user.organization_id,
                Project.manager_id == user.employee_id,
            )
        ).all()
        if managed:
            ids.update(
                db.scalars(
                    select(ProjectAssignment.employee_id).where(
                        ProjectAssignment.project_id.in_(managed),
                        ProjectAssignment.effective_from <= day,
                        or_(
                            ProjectAssignment.effective_to.is_(None),
                            ProjectAssignment.effective_to >= day,
                        ),
                    )
                )
            )
    return ids


def visible_row(db, user, model, key, write=False):
    row = scoped(db, model, key, user)
    if write:
        if not perf.is_admin(user) and row.employee_id != user.employee_id:
            raise HTTPException(404, "Record not found")
    elif row.employee_id not in visible_employee_ids(db, user):
        raise HTTPException(404, "Record not found")
    return row


def monthly_rows(
    db,
    user,
    cycle_id=None,
    period_id=None,
    employee_id=None,
    project_id=None,
    status=None,
):
    ids = visible_employee_ids(db, user)
    result = []
    # Reuse enrichment without broadening the legacy API's ownership semantics.
    # Query rows directly; no process-global filter changes.
    plans = {}
    for p, a, e, project, kpa in db.execute(
        select(EmployeeKpaPlan, EmployeeBusinessRole, Employee, Project, KpaDefinition)
        .join(
            EmployeeBusinessRole,
            EmployeeKpaPlan.assignment_id == EmployeeBusinessRole.id,
        )
        .join(Employee, EmployeeKpaPlan.employee_id == Employee.id)
        .outerjoin(Project, EmployeeBusinessRole.project_id == Project.id)
        .join(KpaDefinition, EmployeeKpaPlan.kpa_id == KpaDefinition.id)
        .where(
            EmployeeKpaPlan.organization_id == user.organization_id,
            EmployeeKpaPlan.employee_id.in_(ids),
            # Deleted employees keep their history but leave dashboards, queues and reports.
            Employee.deleted_at.is_(None),
        )
    ):
        plans[p.id] = {
            **serialize(p),
            "employee_name": e.full_name or e.employee_number,
            "kpa_name": p.kpa_name or p.kpa_description,
            "employee_number": e.employee_number,
            "department_id": e.department_id,
            "section_id": e.section_id,
            "project_id": a.project_id,
            "project_name": project.name if project else None,
            "category": kpa.category,
            "aggregation": kpa.aggregation_method or p.aggregation,
        }
    query = (
        select(MonthlyPerformance, AppraisalPeriod, AppraisalCycle)
        .join(AppraisalPeriod, MonthlyPerformance.period_id == AppraisalPeriod.id)
        .join(AppraisalCycle, AppraisalPeriod.cycle_id == AppraisalCycle.id)
        .where(
            MonthlyPerformance.organization_id == user.organization_id,
            MonthlyPerformance.employee_id.in_(ids),
        )
        .order_by(AppraisalPeriod.start_date)
    )
    if cycle_id:
        query = query.where(AppraisalCycle.id == cycle_id)
    if period_id:
        query = query.where(AppraisalPeriod.id == period_id)
    if employee_id:
        query = query.where(MonthlyPerformance.employee_id == employee_id)
    if status:
        query = query.where(MonthlyPerformance.workflow_status == status)
    records = [
        (m, period, cycle)
        for m, period, cycle in db.execute(query)
        if m.plan_id in plans
        and (not project_id or plans[m.plan_id]["project_id"] == project_id)
    ]
    # Bulk-load evidence and review scope once instead of per row.
    evidence_by_row = current_evidence_map(db, [m.id for m, _, _ in records])
    reviewable = reviewable_ids(db, user) if records else set()
    for m, period, cycle in records:
        p = plans[m.plan_id]
        evidence = evidence_by_row.get(m.id, [])
        result.append(
            {
                **p,
                **serialize(m),
                "status": m.workflow_status,
                "month": str(period.start_date),
                "cycle_id": cycle.id,
                "cycle_name": cycle.name,
                "evidence_count": len(evidence),
                "valid_evidence_count": sum(
                    f.review_status != "Rejected" for f in evidence
                ),
                "missing_evidence": required_mode(db, user, p["evidence_required"]) and not evidence,
                "can_review": m.employee_id in reviewable,
                "can_edit_actual": perf.can_edit_actual(db, user, m, period, cycle),
                "edit_deadline": str(perf.actual_edit_deadline(period)),
            }
        )
    return result


def current_files(files):
    superseded = {f.previous_id for f in files if f.previous_id}
    return [f for f in files if f.id not in superseded and f.review_status != "Deleted"]


def current_evidence(db, monthly_id):
    # Evidence bytes are deferred; callers only need metadata and review state.
    return current_files(
        db.scalars(
            select(PerformanceEvidence)
            .options(defer(PerformanceEvidence.content))
            .where(PerformanceEvidence.monthly_id == monthly_id)
        ).all()
    )


def current_evidence_map(db, monthly_ids):
    grouped = {}
    for start in range(0, len(monthly_ids), 500):
        for f in db.scalars(
            select(PerformanceEvidence)
            .options(defer(PerformanceEvidence.content))
            .where(PerformanceEvidence.monthly_id.in_(monthly_ids[start : start + 500]))
        ):
            grouped.setdefault(f.monthly_id, []).append(f)
    return {key: current_files(files) for key, files in grouped.items()}


def transition(
    db, request, user, key, action, version, remarks, admin_correction=False
):
    perf.lock(db, user)
    row = visible_row(db, user, MonthlyPerformance, key)
    version_check(row, version)
    perf.require_active_kpa(db,db.get(EmployeeKpaPlan,row.plan_id))
    before = row.workflow_status
    if action == "submit":
        visible_row(db, user, MonthlyPerformance, key, write=True)
        if before not in ("Draft", "Returned") or row.actual is None:
            raise HTTPException(409, "Save a draft actual before submitting")
        plan, period, cycle = perf.monthly_context(
            db,
            user,
            row.plan_id,
            row.period_id,
            not (admin_correction and perf.is_admin(user)),
        )
        if cycle.status != "Open" and not (admin_correction and perf.is_admin(user)):
            raise HTTPException(409, "Cycle must be open")
        if not perf.is_admin(user) and not period.start_date <= perf.today(
            db, user
        ) <= perf.actual_edit_deadline(period):
            raise HTTPException(409, "Submission period is closed")
        perf.validate_value(plan, row.actual)
        rules = plan.validation_rules or {}
        if rules.get("variance_threshold") is not None and plan.value_type in (
            "Number",
            "Percentage",
            "Money",
            "Days",
        ):
            target = Decimal(row.target or "0")
            if (
                target > 0
                and Decimal(row.actual) / target * 100
                < Decimal(str(rules["variance_threshold"]))
                and not (row.variance_reason or "").strip()
            ):
                raise HTTPException(
                    422, "A variance reason is required below the configured threshold"
                )
        evidence = current_evidence(db, row.id)
        from app.services.evidence_rules import evidence_required
        if evidence_required(db, plan.organization_id, plan) and not any(f.review_status != "Rejected" for f in evidence):
            raise HTTPException(422, "Upload sufficient evidence before submitting")
        for item in evidence:
            item.review_status = "Pending"
            item.review_remarks = None
        row.workflow_status = "Resubmitted" if before == "Returned" else "Submitted"
    else:
        if not can_review(db, user, row.employee_id):
            raise HTTPException(
                403,
                "Approval permission and review scope are required; self-approval is prohibited",
            )
        if before not in PENDING:
            raise HTTPException(409, "Only pending submissions can be reviewed")
        if action == "review":
            row.workflow_status = "Under Review"
        elif action == "return":
            if not remarks.strip():
                raise HTTPException(422, "Explain the correction required")
            row.workflow_status = "Returned"
        elif action == "approve":
            files = current_evidence(db, row.id)
            plan = db.get(EmployeeKpaPlan, row.plan_id)
            from app.services.evidence_rules import evidence_required
            if evidence_required(db, plan.organization_id, plan) and not files:
                raise HTTPException(422, "Required evidence is missing")
            if any(f.review_status != "Verified" for f in files):
                raise HTTPException(422, "Verify all current evidence before approval")
            row.workflow_status = "Approved"
            row.target_locked = True
        else:
            raise HTTPException(422, "Unknown workflow action")
    row.updated_by = user.id
    db.flush()
    snapshot = serialize(row)
    db.add(
        WorkflowEvent(
            organization_id=user.organization_id,
            employee_id=row.employee_id,
            monthly_id=row.id,
            from_status=before,
            to_status=row.workflow_status,
            remarks=remarks,
            snapshot=snapshot,
            created_by=user.id,
            updated_by=user.id,
        )
    )
    perf.history(
        db,
        request,
        user,
        db.get(EmployeeKpaPlan, row.plan_id),
        "kpa." + action,
        remarks or action,
        snapshot,
    )
    return row


def sync_project_assignment(db, request, user, assignment):
    mappings = db.scalars(
        select(ProjectKpaMapping).where(
            ProjectKpaMapping.organization_id == user.organization_id,
            ProjectKpaMapping.project_id == assignment.project_id,
            ProjectKpaMapping.project_role_id == assignment.role_id,
            ProjectKpaMapping.is_active.is_(True),
        )
    ).all()
    from app.schemas.performance import RoleAssignmentInput
    from app.models import RoleKpaMapping

    for mapping in mappings:
        r = db.scalar(
            select(RoleKpaMapping).where(
                RoleKpaMapping.role_id == mapping.role_id,
                RoleKpaMapping.kpa_id == mapping.kpa_id,
            )
        )
        if not r:
            db.add(
                RoleKpaMapping(
                    organization_id=user.organization_id,
                    role_id=mapping.role_id,
                    kpa_id=mapping.kpa_id,
                    is_active=True,
                    created_by=user.id,
                    updated_by=user.id,
                )
            )
            db.flush()
        a = db.scalar(
            select(EmployeeBusinessRole).where(
                EmployeeBusinessRole.employee_id == assignment.employee_id,
                EmployeeBusinessRole.role_id == mapping.role_id,
                EmployeeBusinessRole.project_id == assignment.project_id,
                EmployeeBusinessRole.effective_from == assignment.effective_from,
            )
        )
        if not a:
            a = perf.assign_role(
                db,
                request,
                user,
                RoleAssignmentInput(
                    employee_id=assignment.employee_id,
                    role_id=mapping.role_id,
                    project_id=assignment.project_id,
                    effective_from=assignment.effective_from,
                    effective_to=assignment.effective_to,
                    reason="Automatic project KPA assignment",
                ),
            )
        else:
            perf.sync_assignment(db, request, user, a)
    # Project-wise KPAs of the employee's login roles: one copy per assigned project.
    from app.models import User
    from app.services.kpa_library import sync_projects
    for account in db.scalars(select(User).where(User.organization_id == user.organization_id, User.employee_id == assignment.employee_id)):
        sync_projects(db, request, user, account)


def aggregate(rows, key, method):
    values = [r[key] for r in rows if r.get(key) is not None]
    if not values:
        return None
    if method == "Latest":
        return values[-1]
    if method == "Manual":
        return None
    try:
        if method == "Weighted":
            weights = (rows[0].get("validation_rules") or {}).get("weights", {})
            terms = [
                (Decimal(r[key]), Decimal(str(weights.get(r["month"][:7], 0))))
                for r in rows
                if r.get(key) is not None
            ]
            if not terms or any(w <= 0 for v, w in terms):
                return None
            return str(sum(v * w for v, w in terms) / sum(w for v, w in terms))
        if method == "Ratio":
            parsed = [str(v).split("/") for v in values]
            numerator = sum(Decimal(v[0]) for v in parsed)
            denominator = sum(Decimal(v[1]) for v in parsed)
            return str(numerator / denominator * 100) if denominator else None
        numbers = [Decimal(v) for v in values]
        return str(sum(numbers) / len(numbers) if method == "Average" else sum(numbers))
    except (InvalidOperation, ValueError, IndexError, ZeroDivisionError):
        return None


def review_summary(db, user, employee_id, cycle_id, review_type):
    rows = monthly_rows(db, user, cycle_id=cycle_id, employee_id=employee_id)
    cycle = scoped(db, AppraisalCycle, cycle_id, user)
    if cycle.start_date.month != 4 or cycle.end_date.month != 3:
        raise HTTPException(422, "Formal reviews require an April–March financial year")
    if review_type == "Mid-Year":
        rows = [r for r in rows if 4 <= date.fromisoformat(r["month"]).month <= 9]
    approved = [r for r in rows if r["status"] in APPROVED]
    end = (
        date(cycle.start_date.year, 9, 30)
        if review_type == "Mid-Year"
        else cycle.end_date
    )
    kpas = []
    from app.services.plan_scope import year_plans
    for plan in year_plans(db, user, db.scalars(
        select(EmployeeKpaPlan).where(
            EmployeeKpaPlan.organization_id == user.organization_id,
            EmployeeKpaPlan.employee_id == employee_id,
            EmployeeKpaPlan.effective_from <= end,
            or_(
                EmployeeKpaPlan.effective_to.is_(None),
                EmployeeKpaPlan.effective_to >= cycle.start_date,
            ),
        )
    )):
        assignment = db.get(EmployeeBusinessRole, plan.assignment_id)
        project = (
            db.get(Project, assignment.project_id) if assignment.project_id else None
        )
        planned = [r for r in rows if r["plan_id"] == plan.id]
        accepted = [r for r in planned if r["status"] in APPROVED]
        kpas.append(
            {
                "kpa_code": plan.kpa_code,
                "kpa_name": plan.kpa_name or plan.kpa_description,
                "project_name": project.name if project else None,
                "unit_name": plan.unit_name,
                "aggregation": plan.aggregation,
                "actual": aggregate(accepted, "actual", plan.aggregation),
                "target": aggregate(planned, "target", plan.aggregation),
                "months": accepted,
                "pending_months": len(planned) - len(accepted),
            }
        )
    return {
        "approved_months": len(approved),
        "pending_months": len(rows) - len(approved),
        "kpas": kpas,
    }



from app.services.evidence_rules import required_mode  # noqa: E402
