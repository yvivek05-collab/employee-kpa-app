import io
import hashlib
from datetime import date
from typing import Literal
from pathlib import PurePath
from urllib.parse import quote
from fastapi import APIRouter, Depends, Request, HTTPException, Query
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select, func, or_
from app.db.session import get_db
from app.core.permissions import current_user, scopes, require
from app.models import (
    Employee,
    User,
    OrganizationNode,
    Project,
    ProjectAssignment,
    ProjectRole,
    BusinessRole,
    ProjectKpaMapping,
    KpaDefinition,
    MonthlyPerformance,
    EmployeeKpaPlan,
    EmployeeBusinessRole,
    PerformanceEvidence,
    WorkflowEvent,
    ProjectActual,
    FormalReview,
    EvidencePolicy,
    AppraisalCycle,
    AppraisalPeriod,
    KpaWorkbookImport,
    TargetRevision,
    AuditLog,
)
from app.schemas.foundation import Input
from app.schemas.performance import MonthlyInput
from app.api.v1.auth import ok
from app.api.v1.performance import (
    performance_user,
    administrator,
    listing,
    evidence_metadata,
)
from app.api.v1.foundation import paging
from app.services import performance as perf, workflow as service, kpa_workbook
from app.services.foundation import scoped, version_check
from app.services.audit import record
from app.repositories.foundation import serialize

router = APIRouter(prefix="/performance/workflow", tags=["Projects KPA workflow"])


HIDDEN_ROLES = ("System Administrator", "Super Admin")


def protect_super_admin(account, user):
    """Only a Super Admin may change a Super Admin's account."""
    if account.is_super_admin and not user.is_super_admin:
        raise HTTPException(403, "Only a Super Admin can change a Super Admin account")


def page_enabled(user, page):
    if user.is_super_admin or any(grant.scope == "organization" and any(permission.permission.code == "admin.users" for permission in grant.role.permissions) for grant in user.grants):
        return True
    return user.show_dashboard if page == "dashboard" else user.show_reports


class WeightageItem(Input):
    plan_id: str
    weightage: str


class WeightageBatch(Input):
    employee_id: str
    cycle_id: str
    rows: list[WeightageItem] = Field(min_length=1, max_length=500)


@router.post('/weightages')
def save_weightages(data: WeightageBatch, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")):
    from decimal import Decimal, InvalidOperation
    perf.lock(db, user)
    employee = scoped(db, Employee, data.employee_id, user)
    cycle = scoped(db, AppraisalCycle, data.cycle_id, user)
    from app.services.plan_scope import year_plans
    plans = year_plans(db, user, db.scalars(select(EmployeeKpaPlan).where(
        EmployeeKpaPlan.organization_id == user.organization_id,
        EmployeeKpaPlan.employee_id == employee.id,
        EmployeeKpaPlan.effective_from <= cycle.end_date,
        or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= cycle.start_date))))
    if len(data.rows) != len(plans) or {row.plan_id for row in data.rows} != {plan.id for plan in plans}:
        raise HTTPException(422, 'Enter a weightage for every active KPA in this financial year')
    from app.services import role_targets
    for plan in plans:
        managed = role_targets.master_managed(db, plan.id, cycle.id)
        if managed and next((r.weightage for r in data.rows if r.plan_id == plan.id), None) not in (plan.weightage, role_targets.fmt_weight(managed.weightage)):
            raise HTTPException(409, f'{plan.kpa_code}: ' + role_targets.MANAGED_MESSAGE)
        from app.services.project_kpa import managed_plan
        if not managed and managed_plan(db, plan.id, cycle.id) and next((r.weightage for r in data.rows if r.plan_id == plan.id), None) != plan.weightage:
            raise HTTPException(409, f'{plan.kpa_code}: ' + role_targets.PROJECT_MANAGED_MESSAGE)
    values = {}
    for row in data.rows:
        try:
            weight = Decimal(row.weightage)
            if not weight.is_finite() or weight < 0 or weight > 100 or weight.as_tuple().exponent < -2:
                raise ValueError()
        except (InvalidOperation, ValueError):
            raise HTTPException(422, 'Weightages must be between 0 and 100 with at most two decimal places')
        values[row.plan_id] = weight
    if sum(values.values()) != Decimal('100'):
        raise HTTPException(422, 'Employee KPA weightages must total exactly 100%')
    for plan in plans:
        old = plan.weightage
        plan.weightage = str(values[plan.id])
        plan.updated_by = user.id
        if old != plan.weightage:
            record(db, request, user, 'kpa.weightage_updated', plan, old={'weightage': old}, new={'weightage': plan.weightage, 'cycle_id': cycle.id})
    db.flush()
    return ok({'employee_id': employee.id, 'cycle_id': cycle.id, 'total': '100', 'updated': len(plans)})


@router.get('/admin/dashboard')
def admin_dashboard(cycle_id: str | None = None, period_id: str | None = None,
                    user=Depends(require('admin.users', True)), db=Depends(get_db, scope="function")):
    from decimal import Decimal, InvalidOperation
    employees = list(db.scalars(select(Employee).where(Employee.organization_id == user.organization_id,
        Employee.deleted_at.is_(None), Employee.status.in_(['Active', 'Transferred']))))
    departments = list(db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == user.organization_id,
        OrganizationNode.kind == 'department', OrganizationNode.is_active.is_(True))))
    all_rows = service.monthly_rows(db, user, cycle_id=cycle_id)
    rows = [row for row in all_rows if not period_id or row['period_id'] == period_id]
    def achievement(row):
        try:
            target, actual = Decimal(str(row['target'])), Decimal(str(row['actual']))
            return float(actual / target * 100) if target > 0 else None
        except (InvalidOperation, ValueError, TypeError, ZeroDivisionError):
            return None
    def state(row):
        value = achievement(row)
        return 'Not Started' if value is None else 'On Target' if value >= 100 else 'At Risk' if value >= 80 else 'Delayed'
    scored = [achievement(row) for row in rows]
    scored = [value for value in scored if value is not None]
    statuses = {name: sum(state(row) == name for row in rows) for name in ('On Target', 'At Risk', 'Delayed', 'Not Started')}
    submitted = {row['employee_id'] for row in rows if row['status'] in ('Submitted', 'Resubmitted', 'Under Review', 'Approved', 'Locked')}
    department_scores = []
    for department in departments:
        values = [achievement(row) for row in rows if row['department_id'] == department.id]
        values = [value for value in values if value is not None]
        department_scores.append({'name': department.name, 'achievement': round(sum(values)/len(values), 1) if values else None,
                                  'records': sum(row['department_id'] == department.id for row in rows)})
    trend = []
    for month in sorted({row['month'][:7] for row in all_rows}):
        monthly = [row for row in all_rows if row['month'].startswith(month)]
        values = [achievement(row) for row in monthly]
        values = [value for value in values if value is not None]
        submitted_month = {row['employee_id'] for row in monthly if row['status'] in ('Submitted', 'Resubmitted', 'Under Review', 'Approved', 'Locked')}
        trend.append({'month': month, 'achievement': round(sum(values)/len(values), 1) if values else None,
                      'submission': round(len(submitted_month)/len(employees)*100, 1) if employees else None})
    risk = [row for row in rows if state(row) in ('At Risk', 'Delayed')]
    risk.sort(key=lambda row: achievement(row) or 0)
    names = {department.id: department.name for department in departments}
    activities = list(db.scalars(select(AuditLog).where(AuditLog.organization_id == user.organization_id,
        ~AuditLog.action.startswith('auth.')).order_by(AuditLog.created_at.desc()).limit(6)))
    return ok({'employees': len(employees), 'kpas': db.scalar(select(func.count()).select_from(KpaDefinition).where(
        KpaDefinition.organization_id == user.organization_id, KpaDefinition.is_active.is_(True))),
        # Departments that have staff, not every entry in the department master list.
        'departments': len({e.department_id for e in employees if e.department_id}), 'submitted': len(submitted), 'pending': len(employees)-len(submitted),
        'statuses': statuses, 'achievement': round(sum(scored)/len(scored), 1) if scored else None,
        'department_scores': department_scores, 'trend': trend,
        'focus': [{'department': names.get(row['department_id'], 'Unassigned'), 'kpa_name': row['kpa_name'],
                   'employee_name': row['employee_name'], 'target': row['target'], 'actual': row['actual'],
                   'achievement': round(achievement(row) or 0, 1), 'status': state(row)} for row in risk[:6]],
        'activities': [{'action': row.action, 'time': row.created_at.isoformat()} for row in activities]})


@router.get("/department-head/dashboard")
def department_head_dashboard(
    cycle_id: str | None = None,
    period_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    from app.services.reporting import headed_department
    from decimal import Decimal, InvalidOperation

    if not page_enabled(user, "dashboard"):
        raise HTTPException(403, "Dashboard is disabled for this account")
    version, department = headed_department(db, user)
    if not department:
        return ok({"configured": False, "structure_published": bool(version), "department": None})
    if not scopes(user, "performance.view") & {"department", "organization"}:
        raise HTTPException(403, "Department performance scope is required")
    employees = list(db.scalars(select(Employee).where(
        Employee.organization_id == user.organization_id,
        Employee.department_id == department.id,
        Employee.deleted_at.is_(None),
        Employee.status.in_(["Active", "Transferred"]))))
    employee_ids = {employee.id for employee in employees} & service.visible_employee_ids(db, user)
    cycle = scoped(db, AppraisalCycle, cycle_id, user) if cycle_id else None
    plans = list(db.scalars(select(EmployeeKpaPlan).where(
        EmployeeKpaPlan.organization_id == user.organization_id,
        EmployeeKpaPlan.employee_id.in_(employee_ids))))
    if cycle:
        plans = [plan for plan in plans if plan.effective_from <= cycle.end_date and (not plan.effective_to or plan.effective_to >= cycle.start_date)]
    from app.services.plan_scope import year_plans
    plans = year_plans(db, user, plans)
    all_rows = [row for row in service.monthly_rows(db, user, cycle_id=cycle_id) if row["employee_id"] in employee_ids]
    rows = [row for row in all_rows if not period_id or row["period_id"] == period_id]

    def achievement(row):
        try:
            target, actual = Decimal(str(row["target"])), Decimal(str(row["actual"]))
            return float(actual / target * 100) if target > 0 else None
        except (InvalidOperation, TypeError, ValueError, ZeroDivisionError):
            return None

    def state(row):
        value = achievement(row)
        return "Not Started" if value is None else "On Target" if value >= 100 else "At Risk" if value >= 80 else "Delayed"

    statuses = {name: sum(state(row) == name for row in rows) for name in ("On Target", "At Risk", "Delayed", "Not Started")}
    evidence_uploaded = sum(bool(row["evidence_count"]) for row in rows)
    submitted_ids = {row["employee_id"] for row in rows if row["status"] in ("Submitted", "Resubmitted", "Under Review", "Approved", "Locked")}
    trend = []
    for month in sorted({row["month"][:7] for row in all_rows}):
        month_rows = [row for row in all_rows if row["month"].startswith(month)]
        scored = [achievement(row) for row in month_rows]
        scored = [value for value in scored if value is not None]
        trend.append({"month": month,
                      "achievement": round(sum(scored) / len(scored), 1) if scored else None})
    # Employee-wise achievement for the month, weakest first; everyone in the department
    # is listed, including those with no figures yet.
    focus = []
    for employee in employees:
        if employee.id not in employee_ids:
            continue
        group = [row for row in rows if row["employee_id"] == employee.id]
        scored = [achievement(row) for row in group]
        scored = [value for value in scored if value is not None]
        focus.append({"name": employee.full_name or employee.employee_number,
                      "achievement": round(sum(scored) / len(scored), 1) if scored else None,
                      "kpas": len(group), "updated": len(scored)})
    focus.sort(key=lambda item: (item["achievement"] is not None, item["achievement"] or 0, item["name"]))
    risk = [row for row in rows if state(row) in ("At Risk", "Delayed")]
    risk.sort(key=lambda row: achievement(row) or 0)
    return ok({
        "configured": True, "structure_published": True,
        "department": {"id": department.id, "name": department.name},
        "structure_version": version.number,
        "employees": len(employee_ids), "total_kpas": len(plans),
        "statuses": statuses, "evidence_uploaded": evidence_uploaded,
        "evidence_total": len(rows), "submitted_employees": len(submitted_ids),
        "trend": trend, "focus": focus,
        "top_risk": [{"kpa_code": row["kpa_code"], "kpa_name": row["kpa_name"],
                      "employee_name": row["employee_name"], "target": row["target"],
                      "actual": row["actual"], "achievement": round(achievement(row) or 0, 1),
                      "status": state(row)} for row in risk[:6]],
        "alerts": {"evidence_pending": sum(bool(row["missing_evidence"]) for row in rows),
                   "submission_pending": len(employee_ids - submitted_ids)},
    })


class MonthlySave(Input):
    rows: list[MonthlyInput] = Field(min_length=1, max_length=500)


@router.post("/monthly/save")
def save_monthly_entries(
    data: MonthlySave,
    request: Request,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    perf.lock(db, user)
    if len({(row.plan_id, row.period_id) for row in data.rows}) != len(data.rows):
        raise HTTPException(422, "Each monthly KPA can appear only once")
    if len({row.period_id for row in data.rows}) != 1:
        raise HTTPException(422, "Save one reporting month at a time")
    for item in data.rows:
        plan, period, cycle = perf.monthly_context(
            db, user, item.plan_id, item.period_id
        )
        perf.require_active_kpa(db,plan)
        row = db.scalar(
            select(MonthlyPerformance).where(
                MonthlyPerformance.plan_id == plan.id,
                MonthlyPerformance.period_id == period.id,
            )
        )
        if not row:
            raise HTTPException(409, "Set the monthly target before saving actuals")
        version_check(row, item.version)
        if not perf.can_edit_actual(db, user, row, period, cycle):
            raise HTTPException(
                409,
                "The month-end + 5 day editing window is closed; only Admin can make changes",
            )
        perf.validate_value(plan, item.value)
        if plan.evidence_required and not any(
            file.review_status != "Rejected"
            for file in service.current_evidence(db, row.id)
        ):
            raise HTTPException(
                422, f"Upload evidence for {plan.kpa_code} before saving"
            )
    result = []
    for item in data.rows:
        row = perf.save_monthly(db, request, user, item, actual=True, correction=True)
        row = service.transition(
            db,
            request,
            user,
            row.id,
            "submit",
            row.version,
            "Monthly actual and evidence saved",
            admin_correction=True,
        )
        result.append(serialize(row))
    return ok(result)


class Action(Input):
    action: Literal["submit", "review", "return", "approve"]
    version: int
    remarks: str = Field(default="", max_length=4000)


class Mapping(Input):
    project_id: str
    kpa_id: str
    role_id: str
    project_role_id: str
    is_active: bool = True


class Verify(Input):
    status: Literal["Verified", "Rejected"]
    remarks: str = Field(default="", max_length=4000)


class Review(Input):
    employee_id: str
    cycle_id: str
    review_type: Literal["Mid-Year", "Annual"]
    self_assessment: str = Field(default="", max_length=10000)
    officer_comments: str = Field(default="", max_length=10000)
    rating: str | None = Field(default=None, max_length=100)
    action: Literal["save", "submit", "finalize"] = "save"
    version: int | None = None


class Authoritative(Input):
    source_monthly_id: str
    value: str = Field(min_length=1, max_length=4000)
    remarks: str = Field(min_length=3, max_length=4000)
    version: int | None = None


class Policy(Input):
    max_mb: int = Field(default=10, ge=1, le=50)
    extensions: list[Literal["pdf", "jpg", "jpeg", "png", "webp", "xlsx", "xls", "csv", "doc", "docx", "txt",
                             "mp4", "mov", "avi", "webm"]] = Field(min_length=1)
    rating_scale: list[str] = Field(default_factory=list, max_length=20)
    # Company Admin rules per module / file type (services/evidence_rules.py); None = unchanged.
    rules: dict | None = None


class ProjectEntry(Input):
    project_id: str
    role_id: str


class MultiProjectAssignment(Input):
    employee_id: str
    # Needed only when projects are added or removed; a role change keeps existing dates.
    effective_from: date | None = None
    effective_to: date | None = None
    # The employee's full project list after saving; empty releases every active project.
    projects: list[ProjectEntry] = Field(default_factory=list, max_length=100)
    reason: str = Field(min_length=3, max_length=2000)


class KpaRules(Input):
    data_type: Literal[
        "Number", "Percentage", "Money", "Days", "Date", "Text", "Boolean", "Ratio"
    ]
    minimum: float | None = None
    maximum: float | None = None
    variance_threshold: float | None = Field(default=None, ge=0)
    weights: dict[str, float] = Field(default_factory=dict)
    version: int


class Weight(Input):
    value: float = Field(ge=0, le=100)


class Revision(Input):
    value: str = Field(min_length=1, max_length=4000)
    reason: str = Field(min_length=3, max_length=4000)
    version: int


class GrantInput(Input):
    role_id: str
    scope: Literal["self", "reports", "department", "organization"]


class SecurityRoleInput(Input):
    name: str = Field(min_length=2, max_length=45)
    permissions: list[str] = Field(default_factory=lambda: ["performance.view", "performance.manage"], min_length=1, max_length=100)


class InaugurationInput(Input):
    user_id: str | None = None


@router.get("/inauguration")
def inauguration_status(user=Depends(require("admin.users", True)), db=Depends(get_db, scope="function")):
    from app.services import inauguration
    return ok(inauguration.status(db, user))


@router.put("/inauguration")
def inauguration_choose(data: InaugurationInput, request: Request, user=Depends(require("admin.users", True)), db=Depends(get_db, scope="function")):
    from app.services import inauguration
    return ok(inauguration.choose(db, request, user, data.user_id))


class InaugurationVoiceInput(Input):
    mode: Literal["system", "recording"] = "system"
    voice: str = Field(default="", max_length=300)
    message: str = Field(min_length=1, max_length=3000)
    audio: str | None = Field(default=None, max_length=2800000)


@router.put("/inauguration/voice")
def inauguration_voice(data: InaugurationVoiceInput, request: Request, user=Depends(require("admin.users", True)), db=Depends(get_db, scope="function")):
    from app.services import inauguration
    return ok(inauguration.save_voice(db, request, user, data))


@router.get("/security")
def security(user=Depends(require("admin.users", True)), db=Depends(get_db, scope="function")):
    from app.models import User, Role, Permission

    accounts = []
    for account in db.scalars(
        select(User).where(User.organization_id == user.organization_id)
    ):
        if account.is_super_admin:
            continue  # Super Admin accounts are not shown to anyone here (2026-11-20; managed in Branding)
        accounts.append(
            {
                "id": account.id,
                "name": account.full_name,
                "employee_id": account.employee_id,
                "email": account.email,
                "active": account.is_active,
                "display_unit": account.display_unit, "show_dashboard": account.show_dashboard,
                "show_reports": account.show_reports,
                # The built-in System Administrator grant (Company Admin, managed by the Super
                # Admin) is shown as "Admin" and cannot be changed here.
                "grants": [
                    {"role_id": g.role_id, "role": "Admin" if g.role.name in HIDDEN_ROLES and not g.role.organization_id else g.role.name,
                     "scope": g.scope, "builtin": g.role.name in HIDDEN_ROLES and not g.role.organization_id}
                    for g in account.grants
                ],
            }
        )
    return ok(
        {
            "accounts": accounts,
            "roles": [
                {
                    "id": r.id,
                    "name": r.name,
                    "custom": r.organization_id == user.organization_id,
                    "permissions": [p.permission.code for p in r.permissions],
                    "assigned_users": usage[0],
                    "project_assignments": usage[1],
                }
                # Built-in roles were removed (migration 20261209); the remaining System Administrator
                # (Company Admin) and any Super Admin role are never listed (2026-11-20).
                for r in db.scalars(
                    select(Role).where(
                        (Role.organization_id == user.organization_id)
                        | (Role.organization_id.is_(None) & Role.name.not_in(HIDDEN_ROLES))
                    ).order_by(Role.name)
                )
                for usage in [role_usage(db, user.organization_id, r.id)]
            ],
            "permissions": [
                p.code
                for p in db.scalars(select(Permission))
                if "organization" in scopes(user, p.code)
            ],
        }
    )


class PageVisibilityInput(Input):
    display_unit: bool | None = None
    show_dashboard: bool
    show_reports: bool


@router.put("/security/accounts/{key}/page-visibility")
def set_page_visibility(
    key: str,
    data: PageVisibilityInput,
    request: Request,
    user=Depends(require("admin.users", True)),
    db=Depends(get_db, scope="function"),
):
    from app.models import User

    account = scoped(db, User, key, user)
    protect_super_admin(account, user)
    old = {"display_unit": account.display_unit, "show_dashboard": account.show_dashboard, "show_reports": account.show_reports}
    if data.display_unit is not None:
        account.display_unit = data.display_unit
    account.show_dashboard = data.show_dashboard
    account.show_reports = data.show_reports
    db.flush()
    record(db, request, user, "security.page_visibility_updated", account, old=old, new=data.model_dump())
    return ok({"display_unit": account.display_unit, "show_dashboard": account.show_dashboard, "show_reports": account.show_reports})


class PasswordResetInput(Input):
    # Blank resets the account to the employee's SAIL Personal Number.
    password: str | None = Field(default=None, max_length=256)


@router.post("/security/accounts/{key}/reset-password")
def reset_account_password(
    key: str,
    data: PasswordResetInput,
    request: Request,
    user=Depends(require("admin.users", True)),
    db=Depends(get_db, scope="function"),
):
    """Administrator sets a new sign-in password for another account.

    The account must choose its own password at the next sign-in, and every
    existing session is signed out. The password itself is never audited.
    """
    from app.core.security import hash_password, hasher
    from app.services import auth as auth_service

    account = scoped(db, User, key, user)
    protect_super_admin(account, user)
    if account.id == user.id:
        raise HTTPException(422, "Use Change password for your own account")
    if data.password:
        account.password_hash = hash_password(data.password)
        mode = "administrator-set"
    else:
        employee = db.get(Employee, account.employee_id) if account.employee_id else None
        if not employee:
            raise HTTPException(422, "Enter a new password: this account is not linked to an employee")
        account.password_hash = hasher.hash(employee.employee_number)
        mode = "personal-number"
    account.must_change_password = True
    auth_service.revoke_all(db, account)
    db.flush()
    record(db, request, user, "security.password_reset", account, new={"mode": mode})
    return ok({"must_change_password": True, "mode": mode})


@router.post("/security/accounts/{key}/grant")
def grant_role(
    key: str,
    data: GrantInput,
    request: Request,
    user=Depends(require("admin.users", True)),
    db=Depends(get_db, scope="function"),
):
    from app.models import User, Role, UserRole

    perf.lock(db, user)
    account = scoped(db, User, key, user)
    protect_super_admin(account, user)
    role = db.get(Role, data.role_id)
    if not role or (
        role.organization_id and role.organization_id != user.organization_id
    ):
        raise HTTPException(404, "Role not found")
    from app.core.permissions import personal_kpa_role
    if personal_kpa_role(role) and data.scope != "self":
        raise HTTPException(422, "KPA roles allow only self access to assigned KPAs")
    if role.name == "Employee" and data.scope != "self":
        raise HTTPException(422, "Employee role requires self scope")
    if role.organization_id is None and role.name in REMOVED_ROLE_NAMES:
        raise HTTPException(422, REMOVED_ROLE_MESSAGE)
    if any(
        "organization" not in scopes(user, p.permission.code) for p in role.permissions
    ):
        raise HTTPException(
            403, "Cannot grant permissions outside administrative scope"
        )
    existing = db.scalar(
        select(UserRole).where(UserRole.user_id == key, UserRole.role_id == role.id)
    )
    old_value = f"{role.name} ({existing.scope})" if existing else None
    if existing:
        existing.scope = data.scope
    else:
        existing = UserRole(user_id=key, role_id=role.id, scope=data.scope)
        db.add(existing)
    db.flush()
    from app.api.v1.people import log_authority
    log_authority(db, user, "role_granted" if not old_value else "role_scope_changed", account, None,
                  old_value, f"{role.name} ({data.scope})")
    record(
        db,
        request,
        user,
        "security.role_granted",
        account,
        new={"role": role.name, "scope": data.scope},
    )
    from app.services.kpa_library import sync_account
    sync_account(db, request, user, account)
    return ok({"role": role.name, "scope": data.scope})


def end_grant(db, user, account, grant):
    """Remove one role from one account and end the KPA assignment that role created.
    Plans, monthly history and evidence are kept."""
    role_id = grant.role_id
    db.delete(grant)
    business = db.scalar(
        select(BusinessRole).where(
            BusinessRole.organization_id == user.organization_id,
            BusinessRole.code == "SEC_" + role_id,
        )
    )
    if business and account.employee_id:
        day = perf.today(db, user)
        for assignment in db.scalars(
            select(EmployeeBusinessRole).where(
                EmployeeBusinessRole.organization_id == user.organization_id,
                EmployeeBusinessRole.employee_id == account.employee_id,
                EmployeeBusinessRole.role_id == business.id,
                EmployeeBusinessRole.effective_to.is_(None),
            )
        ):
            assignment.effective_to = max(day, assignment.effective_from)
            assignment.updated_by = user.id
            for plan in db.scalars(
                select(EmployeeKpaPlan).where(
                    EmployeeKpaPlan.assignment_id == assignment.id,
                    EmployeeKpaPlan.effective_to.is_(None),
                )
            ):
                plan.effective_to = max(assignment.effective_to, plan.effective_from)
                plan.updated_by = user.id
    db.flush()


def role_usage(db, organization_id, role_id):
    """Who still uses a role: login grants and active project assignments."""
    from app.models import UserRole
    users = db.scalar(select(func.count()).select_from(UserRole).where(UserRole.role_id == role_id)) or 0
    mirror = db.scalar(select(ProjectRole.id).where(ProjectRole.organization_id == organization_id, ProjectRole.code == "SEC_" + role_id))
    projects = 0
    if mirror:
        projects = db.scalar(select(func.count()).select_from(ProjectAssignment).where(
            ProjectAssignment.organization_id == organization_id, ProjectAssignment.role_id == mirror,
            ProjectAssignment.status == "Active", ProjectAssignment.effective_to.is_(None))) or 0
    return users, projects


@router.delete("/security/accounts/{key}/roles/{role_id}")
def revoke_role(
    key: str,
    role_id: str,
    request: Request,
    user=Depends(require("admin.users", True)),
    db=Depends(get_db, scope="function"),
):
    from app.models import User, UserRole, BusinessRole

    perf.lock(db, user)
    account = scoped(db, User, key, user)
    protect_super_admin(account, user)
    grant = db.scalar(
        select(UserRole).where(UserRole.user_id == key, UserRole.role_id == role_id)
    )
    if not grant:
        raise HTTPException(404, "This role is not assigned to the account")
    if account.id == user.id and not any(
        g.role_id != role_id
        and g.scope == "organization"
        and any(p.permission.code == "admin.users" for p in g.role.permissions)
        for g in user.grants
    ):
        raise HTTPException(409, "You cannot remove your own only administrative role")
    name, scope = grant.role.name, grant.scope
    end_grant(db, user, account, grant)
    from app.api.v1.people import log_authority
    log_authority(db, user, "role_removed", account, None, f"{name} ({scope})", None)
    record(
        db,
        request,
        user,
        "security.role_revoked",
        account,
        old={"role": name, "scope": scope},
    )
    return ok({"revoked": name})


@router.post("/security/roles")
def create_security_role(
    data: SecurityRoleInput,
    request: Request,
    user=Depends(require("admin.users", True)),
    db=Depends(get_db, scope="function"),
):
    from app.models import Role, Permission, RolePermission
    from sqlalchemy.exc import IntegrityError

    perf.lock(db, user)
    permissions = []
    for code in set(data.permissions):
        permission = db.scalar(select(Permission).where(Permission.code == code))
        if not permission or "organization" not in scopes(user, code):
            raise HTTPException(
                403, "Choose permissions within your administrative scope"
            )
        permissions.append(permission)
    name = data.name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Enter a role name with at least two characters")
    if db.scalar(select(Role.id).where(
        func.lower(func.trim(Role.name)) == name.lower(),
        (Role.organization_id == user.organization_id) | Role.organization_id.is_(None),
    )):
        raise HTTPException(409, "A role with this name already exists")
    role = Role(name=name, organization_id=user.organization_id)
    db.add(role)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A role with this name already exists")
    for permission in permissions:
        db.add(RolePermission(role_id=role.id, permission_id=permission.id))
    record(
        db,
        request,
        user,
        "security.custom_role_created",
        role,
        new={"permissions": sorted(set(data.permissions))},
    )
    from app.services.projects import user_roles

    user_roles(db, user.organization_id)  # usable at once in Project Assignment and KPA roles
    return ok({"id": role.id, "name": role.name})


@router.get("/kpa/{key}")
def kpa_configuration(key: str, user=Depends(administrator), db=Depends(get_db, scope="function")):
    return ok(serialize(scoped(db, KpaDefinition, key, user)))


@router.put("/kpa/{key}/rules")
def kpa_rules(
    key: str,
    data: KpaRules,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    import math, re

    perf.lock(db, user)
    row = scoped(db, KpaDefinition, key, user)
    version_check(row, data.version)
    if (
        data.minimum is not None
        and data.maximum is not None
        and data.minimum > data.maximum
    ):
        raise HTTPException(422, "Minimum cannot exceed maximum")
    values = [
        v
        for v in [data.minimum, data.maximum, data.variance_threshold]
        + list(data.weights.values())
        if v is not None
    ]
    if any(not math.isfinite(v) for v in values):
        raise HTTPException(422, "Rules require finite numbers")
    if any(
        not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m) or w <= 0
        for m, w in data.weights.items()
    ):
        raise HTTPException(422, "Weights require YYYY-MM keys and positive values")
    row.validation_rules = data.model_dump(exclude={"version"})
    row.updated_by = user.id
    db.flush()
    record(db, request, user, "kpa.validation_rules", row, new=row.validation_rules)
    return ok(serialize(row))


REMOVED_ROLE_NAMES = {"Reporting Officer", "Structure Approver"}
REMOVED_ROLE_MESSAGE = ("Reporting Officer and Structure Approver are no longer roles. Reporting officers are chosen in "
                        "Organisation Structure; Department Heads approve structures, and alternate Structure Approvers "
                        "are assigned in Organisation Structure → Structure Approvers.")


@router.post("/project-assignments/batch")
def assign_multiple(
    data: MultiProjectAssignment,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    from app.services.projects import save_employee_projects

    if data.effective_from and data.effective_to and data.effective_to < data.effective_from:
        raise HTTPException(422, "End date cannot precede start date")
    return ok(save_employee_projects(db, request, user, data))


@router.get("/monthly")
def monthly(
    cycle_id: str | None = None,
    period_id: str | None = None,
    employee_id: str | None = None,
    project_id: str | None = None,
    status: str | None = None,
    mode: str = "entry",
    params=Depends(paging),
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    if mode == "reports" and not page_enabled(user, "reports"):
        raise HTTPException(403, "Reports are disabled for this account")
    rows = service.monthly_rows(
        db, user, cycle_id or None, period_id or None, employee_id, project_id, status
    )
    if mode == "reviews":
        rows = [r for r in rows if r["status"] in service.PENDING and r["can_review"]]
    if mode == "approved":
        rows = [r for r in rows if r["status"] in service.APPROVED]
    if mode == "returned":
        rows = [r for r in rows if r["status"] == "Returned"]
    if mode == "pending":
        rows = [r for r in rows if r["status"] in ("Not Started", "Draft", "Returned")]
    if mode == "submissions":
        rows = [r for r in rows if r["status"] not in ("Not Started", "Draft")]
    return listing(rows, params)


def assigned_kpas(db, user, cycle_id):
    cycle = db.get(AppraisalCycle, cycle_id)
    if not cycle or cycle.organization_id != user.organization_id:
        raise HTTPException(404, "Financial year not found")
    rows = [
        p
        for p in perf.plan_rows(db, user, service.visible_employee_ids(db, user))
        if p["effective_from"] <= str(cycle.end_date)
        and (not p["effective_to"] or p["effective_to"] >= str(cycle.start_date))
    ]
    from app.services.plan_scope import empty_ended_ids
    dead = empty_ended_ids(db, rows, perf.today(db, user))
    return [p for p in rows if p["id"] not in dead]


@router.get("/assigned-plans")
def assigned_plans(
    cycle_id: str,
    params=Depends(paging),
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    return listing(assigned_kpas(db, user, cycle_id), params)


@router.get("/annual-matrix/export")
def annual_matrix_export(
    cycle_id: str,
    employee_id: str,
    project_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    if employee_id not in service.visible_employee_ids(db, user):
        raise HTTPException(404, "Employee not found")
    plans = [
        p
        for p in assigned_kpas(db, user, cycle_id)
        if p["employee_id"] == employee_id
        and (not project_id or p["project_id"] == project_id)
    ]
    cycle = scoped(db, AppraisalCycle, cycle_id, user)  # never another company's year
    rows = service.monthly_rows(
        db, user, cycle_id, employee_id=employee_id, project_id=project_id
    )
    monthly = {(r["plan_id"], r["month"][:7]): r for r in rows}
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = "Annual KPA Matrix"
    for col, name in enumerate(["Key Performance Area", "UoM", "Project", "Role"], 1):
        sheet.cell(1, col, name)
        sheet.merge_cells(start_row=1, end_row=2, start_column=col, end_column=col)
    months = []
    for offset in range(12):
        absolute = cycle.start_date.year * 12 + cycle.start_date.month - 1 + offset
        month = date(absolute // 12, absolute % 12 + 1, 1)
        months.append(month.strftime("%Y-%m"))
        col = 5 + offset * 3
        sheet.cell(1, col, month.strftime("%B %Y"))
        sheet.merge_cells(start_row=1, end_row=1, start_column=col, end_column=col + 2)
        for n, label in enumerate(["Target", "Actual", "Evidence"]):
            sheet.cell(2, col + n, label)
    for index, plan in enumerate(plans, 3):
        values = [
            plan["kpa_name"] or plan.get("kpa_description"),
            plan["unit_name"],
            plan["project_name"],
            plan["role_name"],
        ]
        for month in months:
            row = monthly.get((plan["id"], month), {})
            files = service.current_evidence(db, row["id"]) if row else []
            values.extend(
                [
                    row.get("target"),
                    row.get("actual"),
                    "; ".join(f.file_name for f in files),
                ]
            )
        for col, value in enumerate(values, 1):
            cell = sheet.cell(index, col, value)
            if isinstance(value, str):
                cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for row in sheet.iter_rows(min_row=1, max_row=2):
        for cell in row:
            cell.fill = PatternFill("solid", fgColor="12345B")
            cell.font = Font(color="FFFFFF", bold=True)
    sheet.freeze_panes = "C3"
    for col in range(1, 41):
        sheet.column_dimensions[get_column_letter(col)].width = 48 if col == 1 else 18
    content = io.BytesIO()
    book.save(content)
    return Response(
        content.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="annual-kpa-matrix.xlsx"'
        },
    )


@router.post("/monthly/{key}/action")
def action(
    key: str,
    data: Action,
    request: Request,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    return ok(
        serialize(
            service.transition(
                db, request, user, key, data.action, data.version, data.remarks
            )
        )
    )


@router.get("/monthly/{key}/history")
def history(key: str, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    service.visible_row(db, user, MonthlyPerformance, key)
    return ok(
        [
            serialize(r)
            for r in db.scalars(
                select(WorkflowEvent)
                .where(WorkflowEvent.monthly_id == key)
                .order_by(WorkflowEvent.created_at)
            )
        ]
    )


@router.get("/monthly/{key}/evidence")
def evidence(key: str, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    monthly = service.visible_row(db, user, MonthlyPerformance, key)
    period = db.get(AppraisalPeriod, monthly.period_id)
    editable = perf.can_edit_actual(
        db, user, monthly, period, db.get(AppraisalCycle, period.cycle_id)
    )
    current = {e.id for e in service.current_evidence(db, key)}
    return ok(
        [
            {
                **evidence_metadata(e),
                "current": e.id in current,
                "uploader": (
                    db.get(User, e.created_by).full_name
                    if e.created_by and db.get(User, e.created_by)
                    else "Unknown"
                ),
                "can_delete": e.id in current
                and e.review_status != "Deleted"
                and editable,
            }
            for e in db.scalars(
                select(PerformanceEvidence)
                .where(PerformanceEvidence.monthly_id == key)
                .order_by(PerformanceEvidence.created_at)
            )
        ]
    )


class EvidenceDeleteInput(Input):
    ids: list[str] = Field(default_factory=list, max_length=5000)
    date_from: date | None = None
    date_to: date | None = None
    search: str | None = Field(default=None, max_length=160)


@router.get("/evidence-admin")
def evidence_admin(
    date_from: date | None = None,
    date_to: date | None = None,
    include_deleted: bool = False,
    params=Depends(paging),
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    """Every evidence file in the organisation, for the administrator's Evidence Files page."""
    from app.services import data_admin

    rows = data_admin.evidence_rows(
        db, user, date_from=date_from, date_to=date_to,
        search=params["search"] or None, include_deleted=include_deleted)
    result = listing(rows, {**params, "search": ""})
    result["data"]["bytes"] = sum(r["size"] or 0 for r in rows if r["file_kept"])
    return result


@router.post("/evidence-admin/delete")
def evidence_admin_delete(
    data: EvidenceDeleteInput,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    """Permanently erase evidence files (chosen ones, or all uploaded in a date range)."""
    from app.services import data_admin

    perf.lock(db, user)
    return ok(data_admin.delete_evidence_files(
        db, request, user, data.ids, data.date_from, data.date_to, data.search))


@router.get("/evidence/{key}/download")
def download(key: str, request: Request, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files

    row = service.visible_row(db, user, PerformanceEvidence, key)
    result = evidence_files.response(row)
    record(db, request, user, "evidence.downloaded", row, new={"file_name": row.file_name})
    return result


@router.get("/evidence/{key}/preview")
def preview_evidence(key: str, request: Request, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files

    row = service.visible_row(db, user, PerformanceEvidence, key)
    if row.media_type not in evidence_files.PREVIEWABLE:
        raise HTTPException(415, "Preview is not available for this file type. Download it to open it in Excel or Word.")
    result = evidence_files.response(row, inline=True)
    record(db, request, user, "evidence.previewed", row, new={"file_name": row.file_name})
    return result


@router.delete("/evidence/{key}")
def delete_evidence(
    key: str,
    request: Request,
    correction: bool = False,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    perf.lock(db, user)
    row = service.visible_row(db, user, PerformanceEvidence, key, write=True)
    monthly = service.visible_row(
        db, user, MonthlyPerformance, row.monthly_id, write=True
    )
    if not correction and monthly.workflow_status not in (
        "Not Started",
        "Draft",
        "Returned",
    ):
        raise HTTPException(409, "Submitted evidence is locked")
    plan, period, cycle = perf.monthly_context(
        db,
        user,
        monthly.plan_id,
        monthly.period_id,
        not (correction and perf.is_admin(user)),
    )
    if not perf.is_admin(user) and (
        cycle.status != "Open"
        or not period.start_date
        <= perf.today(db, user)
        <= perf.actual_edit_deadline(period)
    ):
        raise HTTPException(409, "This month is not open for evidence changes")
    if row.id not in {f.id for f in service.current_evidence(db, monthly.id)}:
        raise HTTPException(409, "Only current evidence can be removed")
    if correction:
        perf.reopen_saved_entry(db, request, user, monthly, period, cycle)
    # Soft delete: the file is kept (subject to retention) and the removal is audited.
    from app.db.base import utcnow
    row.review_status = "Deleted"
    row.deleted_at, row.deleted_by = utcnow(), user.id
    row.updated_by = user.id
    perf.history(
        db,
        request,
        user,
        plan,
        "kpa.evidence_removed",
        "Evidence removed from monthly record",
        {"evidence_id": row.id, "file_name": row.file_name},
    )
    return ok({"id": row.id, "removed": True})


@router.post("/evidence/{key}/verify")
def verify(
    key: str,
    data: Verify,
    request: Request,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    perf.lock(db, user)
    row = service.visible_row(db, user, PerformanceEvidence, key)
    monthly = db.get(MonthlyPerformance, row.monthly_id)
    if not service.can_review(db, user, row.employee_id):
        raise HTTPException(
            403, "Evidence verification requires approval permission in review scope"
        )
    if monthly.workflow_status not in service.PENDING:
        raise HTTPException(
            409, "Evidence can only be reviewed while submission is pending"
        )
    if row.id not in {e.id for e in service.current_evidence(db, monthly.id)}:
        raise HTTPException(409, "Review the current evidence version")
    if data.status == "Rejected" and not data.remarks.strip():
        raise HTTPException(422, "Rejection remarks are required")
    row.review_status = data.status
    row.review_remarks = data.remarks
    row.updated_by = user.id
    record(
        db,
        request,
        user,
        "kpa.evidence_verified",
        row,
        new={"status": data.status, "remarks": data.remarks},
    )
    return ok(evidence_metadata(row))


@router.post("/evidence/{key}/replace", status_code=201)
async def replace(
    key: str,
    request: Request,
    filename: str = Query(min_length=1, max_length=240),
    correction: bool = False,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    perf.lock(db, user)
    previous = service.visible_row(db, user, PerformanceEvidence, key, write=True)
    monthly = service.visible_row(
        db, user, MonthlyPerformance, previous.monthly_id, write=True
    )
    if not correction and monthly.workflow_status not in (
        "Draft",
        "Returned",
        "Not Started",
    ):
        raise HTTPException(409, "Evidence is locked")
    if previous.id not in {e.id for e in service.current_evidence(db, monthly.id)}:
        raise HTTPException(409, "Replace the current version")
    from app.api.v1.performance import upload_evidence

    request.state.replacing_evidence = True  # a replacement does not add to the file count
    result = await upload_evidence(
        monthly.id,
        request,
        previous.title,
        filename,
        previous.evidence_date,
        previous.description or "",
        correction=correction,
        user=user,
        db=db,
    )
    row = db.get(PerformanceEvidence, result["data"]["id"])
    row.previous_id = previous.id
    row.document_version = previous.document_version + 1
    db.flush()
    record(
        db,
        request,
        user,
        "kpa.evidence_replaced",
        row,
        new={"previous_id": previous.id, "version": row.document_version},
    )
    return ok(evidence_metadata(row))


@router.get("/project-mappings")
def mappings(params=Depends(paging), user=Depends(administrator), db=Depends(get_db, scope="function")):
    rows = []
    for m in db.scalars(
        select(ProjectKpaMapping).where(
            ProjectKpaMapping.organization_id == user.organization_id
        )
    ):
        rows.append(
            {
                **serialize(m),
                "project_name": db.get(Project, m.project_id).name,
                "kpa_code": db.get(KpaDefinition, m.kpa_id).code,
                "kpa_name": db.get(KpaDefinition, m.kpa_id).name,
                "role_name": db.get(BusinessRole, m.role_id).name,
                "project_role_name": db.get(ProjectRole, m.project_role_id).name,
            }
        )
    return listing(rows, params)


@router.post("/project-mappings")
def mapping(
    data: Mapping, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")
):
    perf.lock(db, user)
    for model, key in [
        (Project, data.project_id),
        (KpaDefinition, data.kpa_id),
        (BusinessRole, data.role_id),
        (ProjectRole, data.project_role_id),
    ]:
        if not scoped(db, model, key, user).is_active:
            raise HTTPException(422, "Mappings require active master records")
    row = db.scalar(
        select(ProjectKpaMapping).where(
            ProjectKpaMapping.project_id == data.project_id,
            ProjectKpaMapping.kpa_id == data.kpa_id,
            ProjectKpaMapping.role_id == data.role_id,
        )
    )
    if not row:
        row = ProjectKpaMapping(
            organization_id=user.organization_id,
            created_by=user.id,
            **data.model_dump(),
        )
        db.add(row)
    else:
        if row.project_role_id != data.project_role_id:
            raise HTTPException(
                409,
                "Deactivate and review the existing role mapping before changing its project role",
            )
        row.is_active = data.is_active
    row.updated_by = user.id
    db.flush()
    if data.is_active:
        for assignment in db.scalars(
            select(ProjectAssignment).where(
                ProjectAssignment.organization_id == user.organization_id,
                ProjectAssignment.project_id == data.project_id,
                ProjectAssignment.role_id == data.project_role_id,
                ProjectAssignment.status == "Active",
            )
        ):
            service.sync_project_assignment(db, request, user, assignment)
    record(db, request, user, "kpa.project_mapping", row, new=serialize(row))
    return ok(serialize(row))


@router.post("/workbook/preview")
async def preview(
    request: Request,
    filename: str = Query(min_length=1, max_length=240),
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > 5 * 1024 * 1024:
            raise HTTPException(413, "Workbook limit is 5 MB")
    return ok(
        kpa_workbook.preview(
            db,
            request,
            user,
            bytes(content),
            PurePath(filename.replace("\\", "/")).name,
        )
    )


@router.post("/workbook/{key}/confirm")
def confirm(
    key: str, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")
):
    return ok(kpa_workbook.confirm(db, request, user, key))


@router.get("/workbook/imports")
def imports(params=Depends(paging), user=Depends(administrator), db=Depends(get_db, scope="function")):
    return listing(
        [
            serialize(r)
            for r in db.scalars(
                select(KpaWorkbookImport)
                .where(KpaWorkbookImport.organization_id == user.organization_id)
                .order_by(KpaWorkbookImport.created_at.desc())
            )
            if r.payload.get("kind", "library") == "library"
        ],
        params,
    )


def project_visible(db, user, project):
    if perf.is_admin(user) or "organization" in scopes(user, "performance.view"):
        return True
    if project.manager_id == user.employee_id and user.employee_id:
        return True
    day = perf.today(db, user)
    return bool(
        db.scalar(
            select(ProjectAssignment.id).where(
                ProjectAssignment.project_id == project.id,
                ProjectAssignment.employee_id == user.employee_id,
                ProjectAssignment.effective_from <= day,
                or_end(ProjectAssignment.effective_to, day),
            )
        )
    )


def or_end(column, day):
    from sqlalchemy import or_

    return or_(column.is_(None), column >= day)


@router.get("/projects")
def projects(user=Depends(performance_user), db=Depends(get_db, scope="function")):
    return ok(
        [
            serialize(p)
            for p in db.scalars(
                select(Project).where(Project.organization_id == user.organization_id, Project.is_active.is_(True))
            )
            if project_visible(db, user, p)
        ]
    )


@router.get("/projects/{key}/team")
def team(key: str, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    p = scoped(db, Project, key, user)
    if not project_visible(db, user, p):
        raise HTTPException(404, "Project not found")
    return ok(
        [
            {
                **serialize(a),
                "employee_name": e.full_name,
                "employee_number": e.employee_number,
                "role_name": r.name,
            }
            for a, e, r in db.execute(
                select(ProjectAssignment, Employee, ProjectRole)
                .join(Employee, ProjectAssignment.employee_id == Employee.id)
                .join(ProjectRole, ProjectAssignment.role_id == ProjectRole.id)
                .where(ProjectAssignment.project_id == key)
            )
        ]
    )


@router.get("/project-actuals")
def project_actuals(
    cycle_id: str | None = None, user=Depends(performance_user), db=Depends(get_db, scope="function")
):
    if not page_enabled(user, "reports"):
        raise HTTPException(403, "Reports are disabled for this account")
    rows = []
    for a, p, k, period in db.execute(
        select(ProjectActual, Project, KpaDefinition, AppraisalPeriod)
        .join(Project, ProjectActual.project_id == Project.id)
        .join(KpaDefinition, ProjectActual.kpa_id == KpaDefinition.id)
        .join(AppraisalPeriod, ProjectActual.period_id == AppraisalPeriod.id)
        .where(ProjectActual.organization_id == user.organization_id)
    ):
        if not project_visible(db, user, p) or (
            cycle_id and period.cycle_id != cycle_id
        ):
            continue
        rows.append(
            {
                **serialize(a),
                "project_name": p.name,
                "kpa_code": k.code,
                "kpa_name": k.name,
                "month": str(period.start_date),
            }
        )
    return ok(rows)


@router.post("/project-actuals")
def authoritative(
    data: Authoritative,
    request: Request,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    perf.lock(db, user)
    source = service.visible_row(db, user, MonthlyPerformance, data.source_monthly_id)
    plan = db.get(EmployeeKpaPlan, source.plan_id)
    assignment = db.get(EmployeeBusinessRole, plan.assignment_id)
    if not assignment.project_id:
        raise HTTPException(422, "Select a project contribution")
    project = db.get(Project, assignment.project_id)
    access = scopes(user, "project.actual")
    if not access or not (
        "organization" in access
        or (
            project.manager_id == user.employee_id
            and project_visible(db, user, project)
        )
    ):
        raise HTTPException(
            403, "Project actual entry needs separate project.actual permission"
        )
    if source.workflow_status not in service.APPROVED:
        raise HTTPException(422, "Use an approved contribution with verified evidence")
    if data.value != source.actual:
        raise HTTPException(
            422,
            "Authoritative value must match the approved source; submit a revised contribution for a different value",
        )
    row = db.scalar(
        select(ProjectActual).where(
            ProjectActual.project_id == project.id,
            ProjectActual.kpa_id == plan.kpa_id,
            ProjectActual.period_id == source.period_id,
        )
    )
    if row:
        raise HTTPException(
            409,
            "Authoritative project actual already exists for this KPA and month; duplicate counting is prohibited",
        )
    row = ProjectActual(
        organization_id=user.organization_id,
        project_id=project.id,
        kpa_id=plan.kpa_id,
        period_id=source.period_id,
        value=data.value,
        target=source.target,
        remarks=data.remarks,
        source_monthly_id=source.id,
        status="Approved",
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(row)
    db.flush()
    record(db, request, user, "kpa.project_actual", row, new=serialize(row))
    return ok(serialize(row))


@router.get("/reviews")
def reviews(user=Depends(performance_user), db=Depends(get_db, scope="function")):
    return ok(
        [
            serialize(r)
            for r in db.scalars(
                select(FormalReview).where(
                    FormalReview.organization_id == user.organization_id,
                    FormalReview.employee_id.in_(
                        service.visible_employee_ids(db, user)
                    ),
                )
            )
        ]
    )


@router.post("/reviews")
def review(
    data: Review, request: Request, user=Depends(performance_user), db=Depends(get_db, scope="function")
):
    perf.lock(db, user)
    if data.employee_id not in service.visible_employee_ids(db, user):
        raise HTTPException(404, "Employee not found")
    reviewer = service.can_review(db, user, data.employee_id)
    if (
        not reviewer
        and data.employee_id != user.employee_id
        and not perf.is_admin(user)
    ):
        raise HTTPException(403, "Review access denied")
    row = db.scalar(
        select(FormalReview).where(
            FormalReview.employee_id == data.employee_id,
            FormalReview.cycle_id == data.cycle_id,
            FormalReview.review_type == data.review_type,
        )
    )
    summary = service.review_summary(
        db, user, data.employee_id, data.cycle_id, data.review_type
    )
    if row:
        version_check(row, data.version)
        if row.status == "Finalized":
            raise HTTPException(409, "Finalized review is locked")
    else:
        row = FormalReview(
            organization_id=user.organization_id,
            employee_id=data.employee_id,
            cycle_id=data.cycle_id,
            review_type=data.review_type,
            created_by=user.id,
        )
        db.add(row)
    if data.action == "finalize":
        if not reviewer:
            raise HTTPException(403, "Only a scoped reviewer can finalize")
        if row.status != "Submitted":
            raise HTTPException(409, "Submit self-assessment first")
        if not data.officer_comments.strip():
            raise HTTPException(422, "Officer assessment is required")
        row.officer_comments = data.officer_comments
        row.snapshot = summary
        row.status = "Finalized"
        policy = db.scalar(
            select(EvidencePolicy).where(
                EvidencePolicy.organization_id == user.organization_id
            )
        )
        if data.rating and (
            not policy or data.rating not in (policy.rating_scale or [])
        ):
            raise HTTPException(422, "Choose a rating from the configured review scale")
        row.rating = data.rating
    else:
        if data.employee_id != user.employee_id and not perf.is_admin(user):
            raise HTTPException(403, "Self-assessment belongs to the employee")
        if row.status == "Submitted":
            raise HTTPException(409, "Submitted self-assessment is awaiting review")
        if data.action == "submit" and not data.self_assessment.strip():
            raise HTTPException(422, "Self-assessment is required")
        row.self_assessment = data.self_assessment
        row.snapshot = summary
        row.status = "Submitted" if data.action == "submit" else "Draft"
    row.updated_by = user.id
    db.flush()
    record(db, request, user, "kpa.formal_review", row, new=serialize(row))
    return ok(serialize(row))


@router.get("/review-summary")
def summary(
    employee_id: str,
    cycle_id: str,
    review_type: Literal["Mid-Year", "Annual"],
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    if employee_id not in service.visible_employee_ids(db, user):
        raise HTTPException(404, "Employee not found")
    return ok(service.review_summary(db, user, employee_id, cycle_id, review_type))


@router.get("/policy")
def policy(user=Depends(performance_user), db=Depends(get_db, scope="function")):
    row = db.scalar(
        select(EvidencePolicy).where(
            EvidencePolicy.organization_id == user.organization_id
        )
    )
    from app.models import Organization
    from app.services import evidence_rules
    data = serialize(row) if row else {"max_mb": 10, "extensions": ["pdf", "xlsx", "docx", "jpg", "jpeg", "png"], "rating_scale": []}
    org = db.get(Organization, user.organization_id)
    # Effective rules (with defaults) and what the platform Super Admin permits.
    data["effective"] = evidence_rules.company_rules(db, org)
    data["catalog"] = {k: {"label": v["label"], "extensions": sorted(v["extensions"]), "default_mb": v["default_mb"],
                           "hard_max_mb": evidence_rules.HARD_MAX_MB.get(k, 100)} for k, v in evidence_rules.CATALOG.items()}
    data["modules"] = evidence_rules.MODULES
    return ok(data)


@router.put("/policy")
def save_policy(
    data: Policy, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")
):
    perf.lock(db, user)
    row = db.scalar(
        select(EvidencePolicy).where(
            EvidencePolicy.organization_id == user.organization_id
        )
    )
    if not row:
        row = EvidencePolicy(organization_id=user.organization_id, created_by=user.id)
        db.add(row)
    if len(set(data.rating_scale)) != len(data.rating_scale) or any(
        not r.strip() or len(r) > 100 for r in data.rating_scale
    ):
        raise HTTPException(
            422,
            "Rating scale requires distinct nonempty labels of at most 100 characters",
        )
    from app.models import Organization
    from app.services import evidence_rules
    org = db.get(Organization, user.organization_id)
    if set(data.extensions) - evidence_rules.permitted(org):
        raise HTTPException(422, evidence_rules.NOT_PERMITTED)
    if data.rules is not None:
        evidence_rules.validate_rules(org, data.rules)
        row.rules = data.rules
    row.max_mb = data.max_mb
    row.extensions = data.extensions
    row.rating_scale = data.rating_scale
    row.updated_by = user.id
    db.flush()
    record(db, request, user, "kpa.evidence_policy", row, new=serialize(row))
    return ok(serialize(row))


@router.get("/dashboard")
def dashboard(
    cycle_id: str | None = None,
    period_id: str | None = None,
    section_id: str | None = None,
    scope_mode: str = "Department",
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    if scope_mode == "My" and not page_enabled(user, "dashboard"):
        raise HTTPException(403, "Dashboard is disabled for this account")
    if scope_mode != "My" and not page_enabled(user, "reports"):
        raise HTTPException(403, "Reports are disabled for this account")
    rows = service.monthly_rows(db, user, cycle_id, period_id)
    if scope_mode == "My" and user.employee_id:
        rows = [r for r in rows if r["employee_id"] == user.employee_id]
    section_options = [
        {"id": key, "name": db.get(OrganizationNode, key).name}
        for key in {r["section_id"] for r in rows if r["section_id"]}
    ]
    if section_id:
        rows = [r for r in rows if r["section_id"] == section_id]
    statuses = {
        s: sum(r["status"] == s for r in rows)
        for s in [
            "Not Started",
            "Draft",
            "Submitted",
            "Under Review",
            "Returned",
            "Resubmitted",
            "Approved",
            "Locked",
        ]
    }
    projects = [
        p
        for p in db.scalars(
            select(Project).where(
                Project.organization_id == user.organization_id,
                Project.is_active.is_(True),
            )
        )
        if project_visible(db, user, p)
    ]
    approved = [r for r in rows if r["status"] in service.APPROVED]
    project_rows = project_actuals(cycle_id, user, db)["data"] if page_enabled(user, "reports") else []
    if period_id:
        project_rows = [r for r in project_rows if r["period_id"] == period_id]
    visible = service.visible_employee_ids(db, user)
    plans = db.scalars(
        select(EmployeeKpaPlan).where(
            EmployeeKpaPlan.organization_id == user.organization_id,
            EmployeeKpaPlan.employee_id.in_(visible),
        )
    ).all()
    if scope_mode == "My" and user.employee_id:
        plans = [p for p in plans if p.employee_id == user.employee_id]
    if section_id:
        plans = [
            p for p in plans if db.get(Employee, p.employee_id).section_id == section_id
        ]
    cycle = db.get(AppraisalCycle, cycle_id) if cycle_id else None
    if cycle:
        plans = [
            p
            for p in plans
            if p.effective_from <= cycle.end_date
            and (not p.effective_to or p.effective_to >= cycle.start_date)
        ]
    from app.services.plan_scope import year_plans
    plans = year_plans(db, user, plans)
    return ok(
        {
            "statuses": statuses,
            "sections": section_options,
            "assigned": len(plans),
            "updated": sum(r["actual"] is not None for r in rows),
            "pending": sum(
                r["status"] in ("Not Started", "Draft", "Returned") for r in rows
            ),
            "approved": len(approved),
            "missing_evidence": sum(r["missing_evidence"] for r in rows),
            "employees": len(service.visible_employee_ids(db, user)),
            "projects": [
                {
                    **serialize(p),
                    "contributions": sum(r["project_id"] == p.id for r in rows),
                    "approved": sum(r["project_id"] == p.id for r in approved),
                    "authoritative_actuals": sum(
                        r["project_id"] == p.id for r in project_rows
                    ),
                }
                for p in projects
            ],
            "monthly": rows,
            "project_actuals": project_rows,
            "categories": [
                {"category": c, "count": sum(r["category"] == c for r in rows)}
                for c in sorted({r["category"] for r in rows})
            ],
        }
    )


@router.get("/reports/export")
def export(
    format: Literal["xlsx", "pdf"] = "xlsx",
    cycle_id: str | None = None,
    period_id: str | None = None,
    project_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    if not page_enabled(user, "reports"):
        raise HTTPException(403, "Reports are disabled for this account")
    rows = service.monthly_rows(
        db, user, cycle_id or None, period_id or None, project_id=project_id or None
    )
    fields = [
        "employee_number",
        "employee_name",
        "project_name",
        "kpa_code",
        "kpa_name",
        "month",
        "unit_name",
        "target",
        "actual",
        "status",
        "evidence_count",
    ]
    headers = [
        "SAIL Personal Number",
        "Employee",
        "Project",
        "KPA Code",
        "KPA Description",
        "Month",
        "UoM",
        "Target",
        "Actual",
        "Status",
        "Evidence",
    ]
    data = []
    for row in rows:
        refs = "; ".join(
            f"{e.file_name} [v{e.document_version}, SHA256 {e.sha256}]"
            for e in service.current_evidence(db, row["id"])
        )
        data.append([row.get(f) for f in fields] + [refs])
    headers.append("Evidence references")
    if format == "xlsx":
        from app.api.v1.performance import spreadsheet

        content = spreadsheet(headers, data)
        return Response(
            content,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=kpa-monthly.xlsx"},
        )
    return pdf_report("Monthly KPA Achievement", headers, data, "kpa-monthly.pdf")


def pdf_report(title, headers, data, filename):
    from reportlab.platypus import (
        SimpleDocTemplate,
        Paragraph,
        Table,
        TableStyle,
        Spacer,
    )
    from reportlab.lib.pagesizes import A3, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    from xml.sax.saxutils import escape

    output = io.BytesIO()
    styles = getSampleStyleSheet()
    styles["BodyText"].fontSize = 7
    styles["BodyText"].leading = 10
    doc = SimpleDocTemplate(
        output,
        pagesize=landscape(A3),
        leftMargin=24,
        rightMargin=24,
        topMargin=24,
        bottomMargin=24,
    )
    cells = [
        [
            Paragraph(escape(str(v if v is not None else "")), styles["BodyText"])
            for v in r
        ]
        for r in [headers] + data
    ]
    table = Table(
        cells,
        repeatRows=1,
        colWidths=[(landscape(A3)[0] - 48) / len(headers)] * len(headers),
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAF1FB")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#D9E1EB")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    doc.build(
        [
            Paragraph(title, styles["Heading1"]),
            Paragraph(
                "SAIL · Rourkela Steel Plant · Projects Department", styles["Normal"]
            ),
            Spacer(1, 12),
            table,
        ]
    )
    return Response(
        output.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/reviews/{key}/pdf")
def review_pdf(key: str, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    row = service.visible_row(db, user, FormalReview, key)
    summary = (
        row.snapshot
        if row.status == "Finalized"
        else service.review_summary(
            db, user, row.employee_id, row.cycle_id, row.review_type
        )
    )
    data = [
        [
            r["kpa_code"],
            r["kpa_name"],
            r["project_name"],
            r["unit_name"],
            r["aggregation"],
            r["target"],
            r["actual"],
        ]
        for r in summary.get("kpas", [])
    ]
    data.append(["Self assessment", row.self_assessment, None, None, None, None, None])
    data.append(
        ["Officer assessment", row.officer_comments, None, None, None, None, None]
    )
    data.append(["Configured rating", row.rating, None, None, None, None, None])
    return pdf_report(
        f"{row.review_type} KPA Review · {row.status}",
        ["KPA Code", "Description", "Project", "Unit", "Rule", "Target", "Actual"],
        data,
        "kpa-review.pdf",
    )


@router.get("/project-reports/export")
def project_export(
    format: Literal["xlsx", "pdf"] = "xlsx",
    cycle_id: str | None = None,
    period_id: str | None = None,
    project_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    if not page_enabled(user, "reports"):
        raise HTTPException(403, "Reports are disabled for this account")
    rows = project_actuals(cycle_id or None, user, db)["data"]
    rows = [
        r
        for r in rows
        if (not project_id or r["project_id"] == project_id)
        and (not period_id or r["period_id"] == period_id)
    ]
    contract_types = dict(db.execute(select(Project.id, Project.contract_type).where(Project.organization_id == user.organization_id)).all())
    headers = [
        "Project",
        "Contract Type",
        "KPA Code",
        "KPA Description",
        "Month",
        "Target",
        "Authoritative Actual",
        "Approved source record",
        "Rationale",
    ]
    data = [
        [
            r["project_name"],
            contract_types.get(r["project_id"]) or "",
            r["kpa_code"],
            r["kpa_name"],
            r["month"],
            r["target"],
            r["value"],
            r["source_monthly_id"],
            r["remarks"],
        ]
        for r in rows
    ]
    if format == "pdf":
        return pdf_report(
            "Authoritative Project KPA Report", headers, data, "project-kpa.pdf"
        )
    from app.api.v1.performance import spreadsheet

    return Response(
        spreadsheet(headers, data),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=project-kpa.xlsx"},
    )


@router.get('/my-plans')
def my_plans(request: Request, cycle_id: str, params=Depends(paging), user=Depends(performance_user), db=Depends(get_db, scope="function")):
    from app.services.kpa_library import personal_plans
    cycle = scoped(db, AppraisalCycle, cycle_id, user)
    return listing(personal_plans(db, request, user, cycle), params)


@router.get('/my-monthly')
def my_monthly(request: Request, cycle_id: str, params=Depends(paging), user=Depends(performance_user), db=Depends(get_db, scope="function")):
    from app.services.kpa_library import personal_plans
    cycle = scoped(db, AppraisalCycle, cycle_id, user)
    ids = {p['id'] for p in personal_plans(db, request, user, cycle)}
    if not ids:
        return listing([], params)
    # KPA lines added after the Target Sheet was saved still get the sheet's monthly targets.
    from app.services import sheet_targets
    sheet_targets.apply(db, user.organization_id, cycle, user.id, employee_id=user.employee_id)
    rows = service.monthly_rows(db, user, cycle_id, employee_id=user.employee_id)
    return listing([r for r in rows if r['plan_id'] in ids], params)


@router.delete('/security/roles/{key}')
def delete_security_role(key: str, request: Request, user=Depends(require('admin.users', True)), db=Depends(get_db, scope="function")):
    from sqlalchemy import delete
    from app.models import Role, RolePermission, UserRole, BusinessRole, RoleKpaMapping, ProjectKpaMapping
    perf.lock(db,user)
    role=db.get(Role,key)
    if not role or role.organization_id != user.organization_id:
        raise HTTPException(404,'Custom role not found. Built-in system roles cannot be deleted.')
    if any(g.role_id==key for g in user.grants) and not any(g.role_id!=key and g.scope=='organization' and any(p.permission.code=='admin.users' for p in g.role.permissions) for g in user.grants):
        raise HTTPException(409,'Assign another administrative role before deleting your current administrative role.')
    grants=list(db.scalars(select(UserRole).where(UserRole.role_id==key)))
    users,projects=role_usage(db,user.organization_id,key)
    if users or projects:
        parts=[f'{users} employee login(s)' if users else '',f'{projects} active project assignment(s)' if projects else '']
        raise HTTPException(409,f'"{role.name}" is still assigned to '+' and '.join(p for p in parts if p)+'. Reassign them to another role first, then delete.')
    record(db,request,user,'security.custom_role_deleted',role,old={'name':role.name,'permissions':[p.permission.code for p in role.permissions],'assignments':[{'user_id':g.user_id,'scope':g.scope} for g in grants]})
    business=db.scalar(select(BusinessRole).where(BusinessRole.organization_id==user.organization_id,BusinessRole.code=='SEC_'+key))
    if business:
        business.is_active=False
        business.updated_by=user.id
        for model in (RoleKpaMapping,ProjectKpaMapping):
            for mapping in db.scalars(select(model).where(model.organization_id==user.organization_id,model.role_id==business.id)):
                mapping.is_active=False
                mapping.updated_by=user.id
    if db.bind.dialect.name == 'postgresql':
        db.scalar(select(func.delete_custom_role(key, user.organization_id)))
        db.expire_all()
    else:
        db.execute(delete(UserRole).where(UserRole.role_id==key))
        db.execute(delete(RolePermission).where(RolePermission.role_id==key))
        db.execute(delete(Role).where(Role.id==key))
    db.flush()
    from app.services.projects import user_roles
    user_roles(db, user.organization_id)  # the role's project-role mirror is deactivated
    return ok({'deleted':key,'assignments_removed':len(grants)})


class RoleRenameInput(Input):
    name: str = Field(min_length=2, max_length=45)


@router.put('/security/roles/{key}')
def rename_security_role(key: str, data: RoleRenameInput, request: Request, user=Depends(require('admin.users', True)), db=Depends(get_db, scope="function")):
    """Rename a custom role. Permissions, grants, KPA mappings and project assignments are
    unchanged: they refer to the role by id (mirrors use code SEC_<id>), not by name."""
    from app.models import Role
    perf.lock(db, user)
    role = db.get(Role, key)
    if not role or role.organization_id != user.organization_id:
        raise HTTPException(404, 'Custom role not found. Built-in system roles cannot be renamed.')
    name = data.name.strip()
    if len(name) < 2:
        raise HTTPException(422, 'Enter a role name with at least two characters')
    if db.scalar(select(Role.id).where(func.lower(func.trim(Role.name)) == name.lower(), Role.id != key,
                                       (Role.organization_id == user.organization_id) | Role.organization_id.is_(None))):
        raise HTTPException(409, 'A role with this name already exists')
    old = role.name
    if old == name:
        return ok({'id': role.id, 'name': role.name})
    role.name = name
    db.flush()
    record(db, request, user, 'security.custom_role_renamed', role, old={'name': old}, new={'name': name})
    from app.services.projects import user_roles
    user_roles(db, user.organization_id)  # mirror names follow; codes (and links) stay
    return ok({'id': role.id, 'name': role.name})


class RoleReassignInput(Input):
    target_role_id: str


@router.post('/security/roles/{key}/reassign')
def reassign_security_role(key: str, data: RoleReassignInput, request: Request, user=Depends(require('admin.users', True)), db=Depends(get_db, scope="function")):
    """Move every employee login and active project assignment from one custom role to
    another (so the first can be deleted). Old KPA assignments end today and the new
    role's KPAs are applied; saved KPA records are kept."""
    from app.models import Role, UserRole
    from app.services.kpa_library import sync_account
    from app.services.projects import user_roles
    perf.lock(db, user)
    source, target = db.get(Role, key), db.get(Role, data.target_role_id)
    if not source or source.organization_id != user.organization_id:
        raise HTTPException(404, 'Custom role not found')
    if not target or target.organization_id != user.organization_id:
        raise HTTPException(422, 'Choose another custom role to move the employees to')
    if target.id == source.id:
        raise HTTPException(422, 'Choose a different role')
    user_roles(db, user.organization_id)
    moved = []
    for grant in list(db.scalars(select(UserRole).where(UserRole.role_id == key))):
        account = db.get(User, grant.user_id)
        protect_super_admin(account, user)
        if not db.scalar(select(UserRole.id).where(UserRole.user_id == account.id, UserRole.role_id == target.id)):
            db.add(UserRole(user_id=account.id, role_id=target.id, scope=grant.scope))
        end_grant(db, user, account, grant)
        db.refresh(account)
        sync_account(db, request, user, account)
        moved.append(account.id)
    old_mirror = db.scalar(select(ProjectRole).where(ProjectRole.organization_id == user.organization_id, ProjectRole.code == 'SEC_' + key))
    new_mirror = db.scalar(select(ProjectRole).where(ProjectRole.organization_id == user.organization_id, ProjectRole.code == 'SEC_' + target.id))
    projects_moved = 0
    if old_mirror and new_mirror:
        for assignment in db.scalars(select(ProjectAssignment).where(ProjectAssignment.organization_id == user.organization_id, ProjectAssignment.role_id == old_mirror.id, ProjectAssignment.status == 'Active', ProjectAssignment.effective_to.is_(None))):
            assignment.role_id = new_mirror.id
            assignment.updated_by = user.id
            projects_moved += 1
    db.flush()
    record(db, request, user, 'security.custom_role_reassigned', source, old={'role': source.name},
           new={'target_role': target.name, 'accounts': moved, 'project_assignments': projects_moved})
    return ok({'accounts_moved': len(moved), 'project_assignments_moved': projects_moved, 'target': target.name})


class TeamRoleInput(Input):
    role_id: str


@router.get("/team/roles")
def team_roles(user=Depends(current_user), db=Depends(get_db, scope="function")):
    """A reporting officer's direct reportees and the KPA roles they hold."""
    from app.services import team_roles as team
    return ok(team.overview(db, user))


@router.post("/team/{employee_id}/roles")
def team_grant(employee_id: str, data: TeamRoleInput, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services import team_roles as team
    return ok(team.grant(db, request, user, employee_id, data.role_id))


@router.delete("/team/{employee_id}/roles/{role_id}")
def team_revoke(employee_id: str, role_id: str, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services import team_roles as team
    return ok(team.revoke(db, request, user, employee_id, role_id))


@router.get("/evidence-rules")
def evidence_upload_rules(plan_id: str | None = None, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    """What an employee may upload for one KPA: accepted formats, size per type, limits."""
    from app.models import Organization
    from app.services import evidence_rules
    kpa_id = None
    if plan_id:
        plan = db.get(EmployeeKpaPlan, plan_id)
        if not plan or plan.organization_id != user.organization_id:
            raise HTTPException(404, "KPA not found")
        kpa_id = plan.kpa_id
    rules = evidence_rules.company_rules(db, db.get(Organization, user.organization_id))
    accepted = evidence_rules.accepted_for_kpa(db, user.organization_id, kpa_id)
    categories = {evidence_rules.EXTENSIONS[e][0] for e in accepted}
    return ok({"accepted": accepted, "max_mb": {c: rules["max_mb"][c] for c in categories},
               "max_files": rules["modules"]["kpa"]["max_files"], "max_video_seconds": rules["max_video_seconds"],
               "mandatory": rules["modules"]["kpa"]["mandatory"]})


@router.get("/evidence/{key}/versions")
def evidence_versions(key: str, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    """Every version of a replaced evidence file, newest first."""
    row = service.visible_row(db, user, PerformanceEvidence, key)
    chain, seen = [row], {row.id}
    while chain[-1].previous_id and chain[-1].previous_id not in seen:
        older = db.get(PerformanceEvidence, chain[-1].previous_id)
        if not older or older.organization_id != user.organization_id:
            break
        chain.append(older); seen.add(older.id)
    from app.services import evidence_files
    return ok([{"id": e.id, "version": e.document_version, "file_name": e.file_name, "size": e.size,
                "uploaded_at": e.created_at, "status": e.review_status, "file_kept": evidence_files.available(e)} for e in chain])
