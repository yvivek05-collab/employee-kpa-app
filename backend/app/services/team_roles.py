"""Reporting officers give KPA roles to their direct reportees.

Only custom KPA roles (the roles that carry KPAs, always granted with "self" scope) can be
given this way; administrative, approval and review roles stay with administrators.
"""
from fastapi import HTTPException
from sqlalchemy import select
from app.core.permissions import scopes, personal_kpa_role
from app.core.security import hasher
from app.models import Employee, Role, User, UserRole
from app.services import performance as perf
from app.services.audit import record


def require_officer(user):
    access = scopes(user, "performance.approve")
    if not user.employee_id or not ({"reports", "organization"} & access):
        raise HTTPException(403, "Only reporting officers can assign KPA roles to their team")


def reportees(db, user):
    from app.services.reporting import reports_filter
    require_officer(user)
    return list(db.scalars(select(Employee).where(
        Employee.organization_id == user.organization_id,
        Employee.deleted_at.is_(None),
        Employee.id != user.employee_id,
        reports_filter(db, user, user.employee_id),
    ).order_by(Employee.full_name)))


def reportee(db, user, employee_id):
    employee = next((e for e in reportees(db, user) if e.id == employee_id), None)
    if not employee:
        raise HTTPException(404, "This employee is not one of your direct reportees")
    return employee


def kpa_roles(db, user):
    return [r for r in db.scalars(select(Role).where(Role.organization_id == user.organization_id).order_by(Role.name)) if personal_kpa_role(r)]


def overview(db, user):
    roles = kpa_roles(db, user)
    role_ids = {r.id for r in roles}
    people = reportees(db, user)
    accounts = {a.employee_id: a for a in db.scalars(select(User).where(User.organization_id == user.organization_id, User.employee_id.in_([e.id for e in people])))}
    rows = []
    for e in people:
        account = accounts.get(e.id)
        held = [g.role for g in account.grants if g.role_id in role_ids] if account else []
        rows.append({"id": e.id, "employee_number": e.employee_number, "name": e.full_name or e.employee_number,
                     "has_account": bool(account), "roles": [{"id": r.id, "name": r.name} for r in held]})
    return {"employees": rows, "roles": [{"id": r.id, "name": r.name} for r in roles]}


def grant(db, request, user, employee_id, role_id):
    perf.lock(db, user)
    employee = reportee(db, user, employee_id)
    role = db.get(Role, role_id)
    if not role or role.organization_id != user.organization_id or not personal_kpa_role(role):
        raise HTTPException(422, "Choose a KPA role created in Role Creation")
    account = db.scalar(select(User).where(User.organization_id == user.organization_id, User.employee_id == employee.id))
    created = False
    if not account:
        # Same as an administrator-created account: SAIL Personal Number as the first password,
        # which must be changed at first sign-in.
        account = User(email=employee.email, full_name=employee.full_name or employee.employee_number,
                       password_hash=hasher.hash(employee.employee_number), must_change_password=True,
                       organization_id=user.organization_id, employee_id=employee.id,
                       created_by=user.id, updated_by=user.id)
        db.add(account); db.flush()
        created = True
    if not db.scalar(select(UserRole).where(UserRole.user_id == account.id, UserRole.role_id == role.id)):
        db.add(UserRole(user_id=account.id, role_id=role.id, scope="self")); db.flush()
    db.refresh(account)
    record(db, request, user, "team.kpa_role_granted", account, new={"role": role.name, "employee": employee.employee_number, "account_created": created})
    from app.services.kpa_library import sync_account
    sync_account(db, request, user, account)
    return {"role": role.name, "account_created": created}


def revoke(db, request, user, employee_id, role_id):
    perf.lock(db, user)
    employee = reportee(db, user, employee_id)
    role = db.get(Role, role_id)
    if not role or not personal_kpa_role(role):
        raise HTTPException(422, "Only KPA roles can be removed here")
    account = db.scalar(select(User).where(User.organization_id == user.organization_id, User.employee_id == employee.id))
    grant_row = account and db.scalar(select(UserRole).where(UserRole.user_id == account.id, UserRole.role_id == role.id))
    if not grant_row:
        raise HTTPException(404, "This KPA role is not assigned to the employee")
    db.delete(grant_row); db.flush()
    record(db, request, user, "team.kpa_role_revoked", account, new={"role": role.name, "employee": employee.employee_number})
    return {"role": role.name}
