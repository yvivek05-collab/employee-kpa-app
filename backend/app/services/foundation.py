import calendar
from datetime import date, timedelta
from fastapi import HTTPException
from sqlalchemy import select
from app.models import (
    Organization,
    OrganizationNode,
    Employee,
    AssignmentHistory,
    AppraisalCycle,
    AppraisalPeriod,
    User,
    UserRole,
    Role,
)
from app.repositories.foundation import serialize
from app.services.audit import record
from app.core.security import hash_password
from app.core.permissions import scopes

ASSIGNMENT_FIELDS = [
    "plant_id",
    "department_id",
    "section_id",
    "designation_id",
    "grade_id",
    "location_id",
    "reporting_officer_id",
    "reviewing_officer_id",
    "hr_representative_id",
]


def scoped(db, model, key, user):
    row = db.get(model, key)
    organization_id = (
        row.id
        if isinstance(row, Organization)
        else getattr(row, "organization_id", None)
    )
    if (
        not row
        or organization_id != user.organization_id
        or (isinstance(row, Employee) and row.deleted_at is not None)
    ):
        raise HTTPException(404, "Record not found")
    return row


def version_check(row, version):
    if version is None or row.version != version:
        raise HTTPException(409, "This record changed. Refresh before editing")


def save(db, request, user, model, data, key=None):
    values = data.model_dump(exclude={"version"})
    row = scoped(db, model, key, user) if key else model()
    before = serialize(row) if key else None
    if key:
        version_check(row, data.version)
    if model != Organization:
        values["organization_id"] = user.organization_id
    for field, value in values.items():
        setattr(row, field, value)
    row.updated_by = user.id
    if not key:
        row.created_by = user.id
    db.add(row)
    db.flush()
    record(
        db, request, user, "update" if key else "create", row, before, serialize(row)
    )
    return row


def save_node(db, request, user, data, key=None):
    expected = {"department": "plant", "section": "department"}.get(data.kind)
    if expected:
        parent = (
            scoped(db, OrganizationNode, data.parent_id, user)
            if data.parent_id
            else None
        )
        if not parent or parent.kind != expected or not parent.is_active:
            raise HTTPException(
                422, f"{data.kind.title()} requires an active {expected}"
            )
    elif data.parent_id:
        raise HTTPException(422, "This master type cannot have a parent")
    if key:
        previous = scoped(db, OrganizationNode, key, user)
        if previous.kind != data.kind or previous.parent_id != data.parent_id:
            raise HTTPException(
                409,
                "Master type and parent are immutable; create a new master for transfers",
            )
    return save(db, request, user, OrganizationNode, data, key)


def save_employee(db, request, user, data, key=None):
    # Serialize organization mutations so concurrent reporting changes cannot create a cycle.
    db.scalar(
        select(Organization)
        .where(Organization.id == user.organization_id)
        .with_for_update()
    )
    row = (
        scoped(db, Employee, key, user)
        if key
        else Employee(organization_id=user.organization_id, created_by=user.id)
    )
    before = serialize(row) if key else None
    old_number = row.employee_number if key else None
    # Company user limit (set by the platform Super Admin): a new employee, or one
    # becoming active again, needs a free place.
    becomes_active = data.status in ("Active", "Transferred") and (not key or row.status not in ("Active", "Transferred"))
    if becomes_active:
        from app.services.tenancy import ensure_user_capacity
        ensure_user_capacity(db, user.organization_id)
    if data.email and db.scalar(select(User.id).where(User.email == str(data.email).lower(), User.employee_id.is_distinct_from(row.id if key else None))):
        raise HTTPException(409, "This email ID is already used by another login")
    designation_changed = bool(key and row.designation_id != data.designation_id)
    previous_designation = db.get(OrganizationNode,row.designation_id) if row.designation_id else None

    if key:
        version_check(row, data.version)
    for field in ASSIGNMENT_FIELDS[:6]:
        value = getattr(data, field)
        if value:
            node = scoped(db, OrganizationNode, value, user)
            if node.kind != field.removesuffix("_id") or not node.is_active:
                raise HTTPException(422, f"Invalid {field}")
    if data.department_id:
        department = db.get(OrganizationNode, data.department_id)
        if department.parent_id != data.plant_id:
            raise HTTPException(422, "Department must belong to the selected plant")
    if (
        data.section_id
        and db.get(OrganizationNode, data.section_id).parent_id != data.department_id
    ):
        raise HTTPException(422, "Section must belong to the selected department")
    for field in ASSIGNMENT_FIELDS[6:]:
        value = getattr(data, field)
        seen = {key} if key else set()
        while value:
            if value in seen:
                raise HTTPException(
                    422, "Reporting hierarchy cannot contain a cycle or self-reference"
                )
            seen.add(value)
            manager = scoped(db, Employee, value, user)
            if manager.status not in ("Active", "Transferred"):
                raise HTTPException(422, "Officer must be active")
            value = getattr(manager, field) if field != "hr_representative_id" else None
    assignment = {field: getattr(data, field) for field in ASSIGNMENT_FIELDS}
    changed = not key or any(
        getattr(row, field) != value for field, value in assignment.items()
    )
    if changed:
        old_history = (
            db.scalar(
                select(AssignmentHistory).where(
                    AssignmentHistory.employee_id == row.id,
                    AssignmentHistory.effective_to.is_(None),
                )
            )
            if key
            else None
        )
        if old_history:
            if data.effective_from < old_history.effective_from:
                raise HTTPException(
                    422, "Transfer date cannot precede the current assignment start"
                )
            old_history.effective_to = max(
                old_history.effective_from, data.effective_from - timedelta(days=1)
            )
    for field, value in data.model_dump(
        exclude={"version", "effective_from", "reason"}
    ).items():
        setattr(
            row,
            field,
            str(value).lower() if field == "email" and value is not None else value,
        )
    if designation_changed:
        from app.db.base import utcnow
        row.designation_changed_at = utcnow()
    row.updated_by = user.id
    db.add(row)
    db.flush()
    if changed:
        db.add(
            AssignmentHistory(
                employee_id=row.id,
                effective_from=data.effective_from,
                assignment=assignment,
                reason=data.reason,
                changed_by=user.id,
            )
        )
    if designation_changed:
        new_designation = db.get(OrganizationNode,row.designation_id) if row.designation_id else None
        record(db,request,user,'employee.designation_changed',row,
               {'designation_id':before.get('designation_id'),'designation':previous_designation.name if previous_designation else None},
               {'designation_id':row.designation_id,'designation':new_designation.name if new_designation else None,'changed_at':row.designation_changed_at})
    # Every employee signs in with the SAIL Personal Number (login ID and first password).
    from app.services.accounts import ensure_account, personal_number_changed
    if key:
        personal_number_changed(db, row, old_number)
    else:
        ensure_account(db, row, user.id)
    # Keep linked account identity synchronized without changing historical audit snapshots.
    account = db.scalar(select(User).where(User.employee_id == row.id))
    if account:
        account.full_name, account.email = (
            row.full_name or row.employee_number,
            row.email,
        )
    record(
        db,
        request,
        user,
        "employee.update" if key else "employee.create",
        row,
        before,
        serialize(row),
    )
    return row


def next_month(value, count=1):
    month_index = value.year * 12 + value.month - 1 + count
    return date(month_index // 12, month_index % 12 + 1, 1)


def make_periods(db, cycle):
    start = cycle.start_date
    while start <= cycle.end_date:
        following = next_month(
            start, 3 if cycle.submission_frequency == "Quarterly" else 1
        )
        end = min(following - timedelta(days=1), cycle.end_date)
        deadline = next_month(end).replace(day=cycle.deadline_day)
        grace = deadline + timedelta(days=cycle.grace_days)
        db.add(
            AppraisalPeriod(
                cycle_id=cycle.id,
                start_date=start,
                end_date=end,
                submission_open_date=start,
                submission_deadline=deadline,
                grace_deadline=grace,
                verification_deadline=grace + timedelta(days=7),
                lock_date=grace + timedelta(days=14),
            )
        )
        start = end + timedelta(days=1)


def save_cycle(db, request, user, data, key=None):
    if not key and data.status != "Draft":
        raise HTTPException(422, "Create cycles in Draft before opening them")
    if key:
        old = scoped(db, AppraisalCycle, key, user)
        transitions = {
            "Draft": {"Draft", "Open"},
            "Open": {"Open", "Closed"},
            "Closed": {"Closed", "Archived"},
            "Archived": {"Archived"},
        }
        if data.status not in transitions[old.status]:
            raise HTTPException(409, "Invalid cycle status transition")
        if old.status != "Draft" and any(
            getattr(old, field) != getattr(data, field)
            for field in [
                "name",
                "start_date",
                "end_date",
                "submission_frequency",
                "deadline_day",
                "grace_days",
            ]
        ):
            raise HTTPException(409, "Cycle configuration is immutable after opening")
        rebuild = old.status == "Draft" and any(
            getattr(old, field) != getattr(data, field)
            for field in [
                "start_date",
                "end_date",
                "submission_frequency",
                "deadline_day",
                "grace_days",
            ]
        )
        if rebuild:
            from app.models import MonthlyPerformance

            if db.scalar(
                select(MonthlyPerformance.id)
                .where(
                    MonthlyPerformance.period_id.in_(
                        select(AppraisalPeriod.id).where(
                            AppraisalPeriod.cycle_id == key
                        )
                    )
                )
                .limit(1)
            ):
                raise HTTPException(
                    409,
                    "Cycle dates cannot change after monthly targets have been recorded",
                )
    else:
        rebuild = True
    row = save(db, request, user, AppraisalCycle, data, key)
    if rebuild:
        for period in list(row.periods):
            db.delete(period)
        db.flush()
        make_periods(db, row)
    return row


def provision(db, request, user, data):
    employee = scoped(db, Employee, data.employee_id, user)
    role = db.get(Role, data.role_id)
    if not role:
        raise HTTPException(422, "Role not found")
    if role.organization_id and role.organization_id != user.organization_id:
        raise HTTPException(403, "Role belongs to another organization")
    from app.core.permissions import personal_kpa_role
    if personal_kpa_role(role) and data.scope != "self":
        raise HTTPException(422, "KPA roles allow only self access to assigned KPAs")
    if role.name == "Employee" and data.scope != "self":
        raise HTTPException(422, "Employee accounts must use self scope")
    from app.api.v1.workflow import REMOVED_ROLE_NAMES, REMOVED_ROLE_MESSAGE
    if role.organization_id is None and role.name in REMOVED_ROLE_NAMES:
        raise HTTPException(422, REMOVED_ROLE_MESSAGE)
    for permission in role.permissions:
        if "organization" not in scopes(user, permission.permission.code):
            raise HTTPException(
                403, "Cannot grant a permission outside your administrative scope"
            )
    # Logins now exist for every employee (SAIL Personal Number); reuse it if present.
    account = db.scalar(select(User).where(User.employee_id == employee.id))
    if account and data.password is not None and account.must_change_password:
        # The login was created automatically and never personalised: an administrator
        # may still set its first password here, exactly as when the account was created.
        account.password_hash = hash_password(data.password)
        account.must_change_password = False
    if not account:
        account = User(
            email=employee.email,
            full_name=employee.full_name or employee.employee_number,
            password_hash=hash_password(data.password) if data.password is not None else __import__("app.core.security", fromlist=["hasher"]).hasher.hash(employee.employee_number),
            # The default password is the employee number, which colleagues know:
            # the account can only change its password until it sets its own.
            must_change_password=data.password is None,
            organization_id=user.organization_id,
            employee_id=employee.id,
            created_by=user.id,
            updated_by=user.id,
        )
        db.add(account)
        db.flush()
    existing = db.scalar(select(UserRole).where(UserRole.user_id == account.id, UserRole.role_id == role.id))
    old_value = f"{role.name} ({existing.scope})" if existing else None
    if existing:
        existing.scope = data.scope
    else:
        db.add(UserRole(user_id=account.id, role_id=role.id, scope=data.scope))
    db.flush()
    from app.api.v1.people import log_authority
    log_authority(db, user, "role_granted" if not old_value else "role_scope_changed", account, employee.id,
                  old_value, f"{role.name} ({data.scope})")
    db.refresh(account)
    from app.services.kpa_library import sync_account
    sync_account(db, request, user, account)
    record(
        db,
        request,
        user,
        "account.create",
        account,
        new={"employee_id": employee.id, "role_id": role.id, "scope": data.scope},
    )
    return {"id": account.id, "email": account.email}


def simple_employee_input(db, user, data, key=None):
    from app.schemas.foundation import EmployeeInput

    existing = scoped(db, Employee, key, user) if key else None
    values = (
        {
            field: getattr(existing, field)
            for field in EmployeeInput.model_fields
            if hasattr(existing, field)
        }
        if existing
        else {}
    )
    values.update(
        data.model_dump(
            exclude={"reporting_officer_sail_id", "reviewing_officer_sail_id"},
            exclude_unset=True,
        )
    )
    if "department_id" in data.model_fields_set:
        department = (
            scoped(db, OrganizationNode, data.department_id, user)
            if data.department_id
            else None
        )
        if department and (department.kind != "department" or not department.is_active):
            raise HTTPException(422, "Choose an active department")
        values["plant_id"] = (
            department.parent_id if department else values.get("plant_id")
        )
        if existing and existing.department_id != data.department_id and "section_id" not in data.model_fields_set:
            values["section_id"] = None
    if existing and "full_name" not in data.model_fields_set:
        values["full_name"] = existing.full_name
    for role in ["reporting_officer", "reviewing_officer"]:
        if role + "_sail_id" not in data.model_fields_set:
            continue
        number = getattr(data, role + "_sail_id")
        officer = (
            db.scalar(
                select(Employee).where(
                    Employee.organization_id == user.organization_id,
                    Employee.employee_number == number,
                )
            )
            if number
            else None
        )
        if number and not officer:
            raise HTTPException(
                422,
                f'{role.replace("_", " ").title()} SAIL ID must belong to an existing employee',
            )
        values[role + "_id"] = officer.id if officer else None
    values["effective_from"] = date.today()
    values["reason"] = (
        "Employee details updated" if existing else "Employee record created"
    )
    return EmployeeInput.model_validate(values)


def add_employee_identifiers(db, user, rows):
    """Resolve officer IDs once for a paginated list without exposing other organizations."""
    node_ids = {
        r.get(field) for r in rows for field in ["department_id", "designation_id"]
    } - {None}
    names = (
        dict(
            db.execute(
                select(OrganizationNode.id, OrganizationNode.name).where(
                    OrganizationNode.organization_id == user.organization_id,
                    OrganizationNode.id.in_(node_ids),
                )
            ).all()
        )
        if node_ids
        else {}
    )
    for r in rows:
        r["department_name"] = names.get(r.get("department_id"))
        r["designation_name"] = names.get(r.get("designation_id"))
    from app.services.reporting import apply_officers

    apply_officers(db, user, rows)
    ids = {
        row.get(field)
        for row in rows
        for field in ["reporting_officer_id", "reviewing_officer_id"]
    } - {None}
    identifiers = (
        dict(
            db.execute(
                select(Employee.id, Employee.employee_number).where(
                    Employee.organization_id == user.organization_id,
                    Employee.id.in_(ids),
                )
            ).all()
        )
        if ids
        else {}
    )
    for row in rows:
        row["reporting_officer_sail_id"] = identifiers.get(
            row.get("reporting_officer_id")
        )
        row["reviewing_officer_sail_id"] = identifiers.get(
            row.get("reviewing_officer_id")
        )
    return rows


def delete_employee(db, request, user, key, data):
    from app.db.base import utcnow
    from app.services.auth import revoke_all

    row = scoped(db, Employee, key, user)
    version_check(row, data.version)
    before = serialize(row)
    row.deleted_at = utcnow()
    row.deleted_by = user.id
    row.updated_by = user.id
    row.status = "Inactive"
    account = db.scalar(select(User).where(User.employee_id == row.id))
    if account:
        account.is_active = False
        revoke_all(db, account)
    db.flush()
    record(
        db,
        request,
        user,
        "employee.delete",
        row,
        before,
        {
            "reason": data.reason,
            "deleted_at": row.deleted_at,
            "login_disabled": bool(account),
        },
    )
