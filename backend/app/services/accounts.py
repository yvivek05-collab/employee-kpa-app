"""Every employee signs in with the SAIL Personal Number.

Login ID: the SAIL Personal Number (employees.employee_number).
First password: the same number. The account must set its own password at first
sign-in (must_change_password). Accounts are created without any role; roles are
still given only in Users & Roles (or Team KPA Roles by a reporting officer).
"""
import uuid
from sqlalchemy import select, text
from app.core.security import hasher
from app.db.base import utcnow
from app.models import User


def ensure_account(db, employee, actor_id=None):
    """Create the employee's login if it is missing. Returns (account, created)."""
    account = db.scalar(select(User).where(User.employee_id == employee.id))
    if account:
        return account, False
    email = (employee.email or "").lower() or None
    if email and db.scalar(select(User.id).where(User.email == email)):
        email = None  # e-mail already used by another login; the Personal Number still works
    account = User(
        email=email,
        full_name=employee.full_name or employee.employee_number,
        password_hash=hasher.hash(employee.employee_number),
        must_change_password=True,
        organization_id=employee.organization_id,
        employee_id=employee.id,
        is_active=employee.deleted_at is None,
        created_by=actor_id,
        updated_by=actor_id,
    )
    db.add(account)
    db.flush()
    return account, True


def personal_number_changed(db, employee, old_number):
    """Keep the first password equal to the Personal Number while it is still the default."""
    account = db.scalar(select(User).where(User.employee_id == employee.id))
    if account and account.must_change_password and old_number != employee.employee_number:
        try:
            still_default = hasher.verify(account.password_hash, old_number)
        except Exception:
            still_default = False
        if still_default:
            account.password_hash = hasher.hash(employee.employee_number)


def create_missing_accounts(connection):
    """Plain-SQL version for migrations: one login per employee that has none.
    Existing accounts and their passwords are never changed. Returns the count created."""
    rows = connection.execute(text(
        "SELECT e.id, e.organization_id, e.employee_number, e.full_name, e.email FROM employees e "
        "WHERE e.deleted_at IS NULL AND NOT EXISTS (SELECT 1 FROM users u WHERE u.employee_id = e.id)"
    )).all()
    taken = {r[0] for r in connection.execute(text("SELECT lower(email) FROM users WHERE email IS NOT NULL"))}
    now = utcnow()
    for employee_id, organization_id, number, name, email in rows:
        email = (email or "").lower() or None
        if email in taken:
            email = None
        if email:
            taken.add(email)
        connection.execute(
            text(
                "INSERT INTO users (id, created_at, updated_at, email, full_name, password_hash,"
                " organization_id, employee_id, is_active, show_dashboard, show_reports,"
                " must_change_password, is_super_admin) VALUES (:id, :now, :now, :email, :name,"
                " :hash, :org, :employee, :yes, :yes, :yes, :yes, :no)"
            ),
            {"id": str(uuid.uuid4()), "now": now, "email": email, "name": name or number,
             "hash": hasher.hash(number), "org": organization_id, "employee": employee_id,
             "yes": True, "no": False},
        )
    return len(rows)
