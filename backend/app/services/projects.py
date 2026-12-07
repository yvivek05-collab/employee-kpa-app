from datetime import date, timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select, or_, and_, exists
from app.models import (
    Organization,
    Employee,
    OrganizationNode,
    Project,
    ProjectStatus,
    ProjectRole,
    ProjectCategory,
    ProjectAssignment,
    ProjectAssignmentHistory,
    ProjectPolicy,
)
from app.core.permissions import scopes, employee_filter
from app.services.foundation import scoped, version_check
from app.services.audit import record
from app.repositories.foundation import serialize


def project_filter(db, user, permission="project.view"):
    access = scopes(user, permission)
    base = Project.organization_id == user.organization_id
    if "organization" in access:
        return base
    today = date.today()
    permitted = select(Employee.id).where(employee_filter(db, user, "employee.view"))
    member = exists(
        select(ProjectAssignment.id).where(
            ProjectAssignment.project_id == Project.id,
            ProjectAssignment.employee_id.in_(permitted),
            ProjectAssignment.effective_from <= today,
            or_(
                ProjectAssignment.effective_to.is_(None),
                ProjectAssignment.effective_to >= today,
            ),
        )
    )
    return and_(base, member) if access else and_(base, False)


def get_project(db, user, key, permission="project.view"):
    row = db.scalar(
        select(Project).where(Project.id == key, project_filter(db, user, permission))
    )
    if not row:
        raise HTTPException(404, "Project not found")
    return row


def active_employee(db, user, key):
    row = scoped(db, Employee, key, user)
    if row.status not in ("Active", "Transferred"):
        raise HTTPException(422, "Employee must be active")
    return row


def sync_monitoring_completion(db, project):
    """Propagate the shared actual finish to an existing monitoring record."""
    from app.models import PmProject
    from app.services.monitoring_rules import COMPLETED

    if project.actual_completion_date and project.id:
        monitoring = db.get(PmProject, project.id)
        if monitoring and not monitoring.dropped:
            monitoring.stage = max(monitoring.stage, COMPLETED)
            monitoring.completed_on = project.actual_completion_date
            monitoring.progress = Decimal(100)


def save_project(db, request, user, data, key=None):
    row = (
        scoped(db, Project, key, user)
        if key
        else Project(organization_id=user.organization_id, created_by=user.id)
    )
    before = serialize(row) if key else None
    if key:
        version_check(row, data.version)
    status = scoped(db, ProjectStatus, data.status_id, user)
    if not status.is_active:
        raise HTTPException(422, "Choose an active project status")
    if status.is_closed and "organization" not in scopes(user, "project.close"):
        raise HTTPException(403, "Closing projects requires project.close permission")
    if data.category_id:
        scoped(db, ProjectCategory, data.category_id, user)
    for name in ["manager_id", "head_id"]:
        if getattr(data, name):
            active_employee(db, user, getattr(data, name))
    for name in ["plant", "department"]:
        key_value = getattr(data, name + "_id")
        if key_value:
            master = scoped(db, OrganizationNode, key_value, user)
            if master.kind != name or not master.is_active:
                raise HTTPException(422, "Invalid " + name)
            if name == "department" and master.parent_id != data.plant_id:
                raise HTTPException(422, "Department must belong to the selected plant")
    exclude = {"version", "reason"}
    if key and "contract_type" not in data.model_fields_set:
        exclude.add("contract_type")  # a client that does not send it keeps the stored type
    for k, v in data.model_dump(exclude=exclude).items():
        setattr(row, k, v)
    if row.contract_type in ("EPC",) and row.project_value is None:
        raise HTTPException(422, f"CAPEX is required for {row.contract_type} contracts")
    if row.actual_completion_date and (not before or str(row.actual_completion_date) != str(before.get("actual_completion_date"))):
        from app.api.v1.monitoring import require_completion_certificate
        from app.models import PmProject
        require_completion_certificate(db, user, row, db.get(PmProject, key) if key else None)
    sync_monitoring_completion(db, row)
    row.updated_by = user.id
    db.add(row)
    db.flush()
    record(
        db,
        request,
        user,
        "project.update" if key else "project.create",
        row,
        before,
        {"project": serialize(row), "reason": data.reason},
    )
    from app.services import project_kpa  # Project Manager KPAs follow the project's manager
    project_kpa.safe_sync(db, request, user, {row.id})
    return row


def overlaps(start, end, other_start, other_end):
    return start <= (other_end or date.max) and other_start <= (end or date.max)


def assignment_event(db, request, user, row, action, reason, effective):
    snapshot = serialize(row)
    db.add(
        ProjectAssignmentHistory(
            assignment_id=row.id,
            action=action,
            effective_date=effective,
            reason=reason,
            actor_id=user.id,
            snapshot=snapshot,
        )
    )
    record(
        db,
        request,
        user,
        "project.assignment." + action,
        row,
        new={"assignment": snapshot, "reason": reason},
    )


def assign(db, request, user, data, previous=None):
    # Serialize employee allocation mutations; cap checks and creation share the transaction.
    db.scalar(
        select(Organization)
        .where(Organization.id == user.organization_id)
        .with_for_update()
    )
    active_employee(db, user, data.employee_id)
    project = scoped(db, Project, data.project_id, user)
    if not project.is_active or db.get(ProjectStatus, project.status_id).is_closed:
        raise HTTPException(409, "Project is inactive or closed")
    user_roles(db, user.organization_id)
    role = scoped(db, ProjectRole, data.role_id, user)
    if not role.is_active or not is_user_role_code(role.code):
        raise HTTPException(422, "Choose a role created in Users & Roles")
    for officer in [data.reporting_officer_id, data.manager_id]:
        if officer:
            active_employee(db, user, officer)
            if officer == data.employee_id:
                raise HTTPException(422, "Employee cannot be their own project officer")
    assignments = db.scalars(
        select(ProjectAssignment).where(
            ProjectAssignment.employee_id == data.employee_id,
            ProjectAssignment.organization_id == user.organization_id,
        )
    ).all()
    intervals = [
        a
        for a in assignments
        if overlaps(
            data.effective_from, data.effective_to, a.effective_from, a.effective_to
        )
    ]
    if any(a.project_id == data.project_id for a in intervals):
        raise HTTPException(
            409, "Employee already has an overlapping assignment to this project"
        )
    if data.primary_project and any(a.primary_project for a in intervals):
        raise HTTPException(409, "Only one primary project is allowed on any date")
    policy = db.get(ProjectPolicy, user.organization_id)
    if policy and policy.allocation_cap:
        boundaries = {data.effective_from} | {
            a.effective_from
            for a in intervals
            if a.effective_from >= data.effective_from
        }
        for day in boundaries:
            if data.effective_to and day > data.effective_to:
                continue
            total = data.allocation_percentage + sum(
                (
                    a.allocation_percentage
                    for a in intervals
                    if a.effective_from <= day
                    and (not a.effective_to or a.effective_to >= day)
                ),
                Decimal(0),
            )
            if total > policy.allocation_cap:
                raise HTTPException(
                    422, f"Allocation exceeds organization cap on {day}"
                )
    row = ProjectAssignment(
        **data.model_dump(exclude={"reason"}),
        organization_id=user.organization_id,
        created_by=user.id,
        updated_by=user.id,
        previous_id=previous,
    )
    db.add(row)
    db.flush()
    assignment_event(
        db, request, user, row, "assigned", data.reason, data.effective_from
    )
    from app.services.workflow import sync_project_assignment
    sync_project_assignment(db, request, user, row)
    return row


def change_assignment(db, request, user, key, data):
    db.scalar(
        select(Organization)
        .where(Organization.id == user.organization_id)
        .with_for_update()
    )
    row = scoped(db, ProjectAssignment, key, user)
    version_check(row, data.version)
    if row.status != "Active":
        raise HTTPException(409, "This assignment has already been revised or released")
    if data.effective_date <= row.effective_from or (
        row.effective_to and data.effective_date > row.effective_to + timedelta(days=1)
    ):
        raise HTTPException(
            422, "Change date must follow assignment start and fall within its range"
        )
    if data.replacement and (
        data.replacement.employee_id != row.employee_id
        or data.replacement.effective_from != data.effective_date
    ):
        raise HTTPException(
            422, "Replacement must retain employee and start on the change date"
        )
    row.effective_to = data.effective_date - timedelta(days=1)
    row.status = "Revised" if data.replacement else "Released"
    row.updated_by = user.id
    db.flush()
    assignment_event(
        db,
        request,
        user,
        row,
        "revised" if data.replacement else "released",
        data.reason,
        data.effective_date,
    )
    return (
        assign(db, request, user, data.replacement, row.id) if data.replacement else row
    )


def user_roles(db, organization_id):
    """Roles come only from Users & Roles (custom security roles). Mirror each one as a
    project role and a KPA (business) role with code SEC_<role id>; project roles that do
    not belong to a user-created role (e.g. the old built-in Team Member / Project Manager /
    Project Lead) are deactivated so they can no longer be chosen. Returns the active
    project roles, ordered by name."""
    from app.models import Role, BusinessRole

    custom = {
        r.id: r.name
        for r in db.scalars(select(Role).where(Role.organization_id == organization_id))
    }
    result = []
    for model in (ProjectRole, BusinessRole):
        rows = {
            r.code: r
            for r in db.scalars(select(model).where(model.organization_id == organization_id))
        }
        for role_id, name in custom.items():
            row = rows.get("SEC_" + role_id)
            if not row:
                row = model(organization_id=organization_id, code="SEC_" + role_id, name=name, is_active=True)
                db.add(row)
            elif row.name != name or not row.is_active:
                row.name, row.is_active = name, True
            if model is ProjectRole:
                result.append(row)
        if model is ProjectRole:
            for code, row in rows.items():
                if row.is_active and not (code.startswith("SEC_") and code[4:] in custom):
                    row.is_active = False
    db.flush()
    return sorted(result, key=lambda r: r.name.casefold())


def is_user_role_code(code):
    return bool(code) and code.startswith("SEC_")


def release_assignment(db, request, user, row, release_date, reason):
    """End a project assignment from release_date; its project KPAs stop showing."""
    from app.models import EmployeeBusinessRole

    end = max(row.effective_from, release_date - timedelta(days=1))
    for role in db.scalars(
        select(EmployeeBusinessRole).where(
            EmployeeBusinessRole.organization_id == user.organization_id,
            EmployeeBusinessRole.employee_id == row.employee_id,
            EmployeeBusinessRole.project_id == row.project_id,
            EmployeeBusinessRole.effective_from == row.effective_from,
        )
    ):
        if not role.effective_to or role.effective_to > end:
            role.effective_to = end
            role.updated_by = user.id
    row.effective_to = end
    row.status = "Released"
    row.updated_by = user.id
    db.flush()
    assignment_event(db, request, user, row, "released", reason, release_date)


def save_employee_projects(db, request, user, data):
    """Save an employee's project list as shown on the Project Assignment page:
    ticked projects that are new are assigned from effective_from, ticked projects already
    assigned keep their dates and take the chosen role, and active projects that were
    unticked are released from effective_from. Works for one project or many."""
    from app.services.workflow import sync_project_assignment

    db.scalar(
        select(Organization)
        .where(Organization.id == user.organization_id)
        .with_for_update()
    )
    active_employee(db, user, data.employee_id)
    if len({p.project_id for p in data.projects}) != len(data.projects):
        raise HTTPException(422, "Select each project once")
    roles = {r.id for r in user_roles(db, user.organization_id)}
    current = {
        a.project_id: a
        for a in db.scalars(
            select(ProjectAssignment).where(
                ProjectAssignment.organization_id == user.organization_id,
                ProjectAssignment.employee_id == data.employee_id,
                ProjectAssignment.status == "Active",
            )
        )
    }
    chosen = {p.project_id: p.role_id for p in data.projects}
    # Projects left as they are may keep an older role; anything added or changed needs a
    # role created in Users & Roles.
    if any(
        role not in roles
        for project, role in chosen.items()
        if project not in current or current[project].role_id != role
    ):
        raise HTTPException(422, "Choose a role created in Users & Roles for each project")
    added = [p for p in chosen if p not in current]
    removed = [a for p, a in current.items() if p not in chosen]
    changed = [a for p, a in current.items() if p in chosen and a.role_id != chosen[p]]
    if (added or removed) and not data.effective_from:
        raise HTTPException(422, "Enter the effective from date for added or removed projects")
    if not (added or removed or changed):
        raise HTTPException(422, "No changes to save")
    result = {"added": [], "updated": [], "released": []}
    for row in removed:
        release_assignment(db, request, user, row, data.effective_from, data.reason)
        result["released"].append(serialize(row))
    for row in changed:
        row.role_id = chosen[row.project_id]
        row.updated_by = user.id
        db.flush()
        assignment_event(db, request, user, row, "role_changed", data.reason, date.today())
        sync_project_assignment(db, request, user, row)
        result["updated"].append(serialize(row))
    from app.schemas.modules import AssignmentInput

    for project_id in added:
        row = assign(
            db,
            request,
            user,
            AssignmentInput(
                employee_id=data.employee_id,
                project_id=project_id,
                role_id=chosen[project_id],
                effective_from=data.effective_from,
                effective_to=data.effective_to,
                reason=data.reason,
            ),
        )
        result["added"].append(serialize(row))
    return result


def assignment_rows(db, user, project_id=None, employee_id=None):
    query = select(ProjectAssignment).where(
        ProjectAssignment.organization_id == user.organization_id
    )
    if project_id:
        get_project(db, user, project_id)
        query = query.where(ProjectAssignment.project_id == project_id)
    if employee_id:
        from app.core.permissions import scoped_employee

        scoped_employee(db, user, employee_id)
        query = query.where(ProjectAssignment.employee_id == employee_id)
    if "organization" not in scopes(user, "project.view"):
        query = query.where(
            ProjectAssignment.employee_id.in_(
                select(Employee.id).where(employee_filter(db, user))
            )
        )
    return query


def enrich_assignments(db, rows):
    employees = {
        r.id: r
        for r in db.scalars(
            select(Employee).where(Employee.id.in_({r["employee_id"] for r in rows}))
        )
    }
    projects = {
        r.id: r.name
        for r in db.scalars(
            select(Project).where(Project.id.in_({r["project_id"] for r in rows}))
        )
    }
    roles = {
        r.id: r.name
        for r in db.scalars(
            select(ProjectRole).where(ProjectRole.id.in_({r["role_id"] for r in rows}))
        )
    }
    for r in rows:
        e = employees[r["employee_id"]]
        r.update(
            employee_name=e.full_name or e.employee_number,
            employee_number=e.employee_number,
            project_name=projects.get(r["project_id"]),
            role_name=roles.get(r["role_id"]),
        )
    return rows
