"""Portal inauguration: an administrator picks the user who inaugurates the portal.
On that user's next sign-in the portal plays the ceremony once and records it."""
from datetime import datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select
from app.models import PortalInauguration, User, Employee
from app.services.audit import record


def _row(db, organization_id):
    return db.get(PortalInauguration, organization_id)


def pending_for(db, user):
    """True when this user was chosen and the portal has not been inaugurated yet."""
    row = _row(db, user.organization_id)
    return bool(row and row.user_id == user.id and not row.inaugurated_at)


def _name(db, account):
    if not account:
        return None
    employee = db.get(Employee, account.employee_id) if account.employee_id else None
    number = f" ({employee.employee_number})" if employee and employee.employee_number else ""
    return (account.full_name or account.email or "User") + number


def status(db, user):
    row = _row(db, user.organization_id)
    chosen = db.get(User, row.user_id) if row and row.user_id else None
    accounts = [
        {"id": a.id, "name": _name(db, a)}
        for a in db.scalars(
            select(User).where(User.organization_id == user.organization_id, User.is_active.is_(True))
        )
    ]
    return {
        "user_id": chosen.id if chosen else None,
        "user_name": _name(db, chosen),
        "selected_at": row.selected_at if row else None,
        "inaugurated_at": row.inaugurated_at if row else None,
        "accounts": sorted(accounts, key=lambda a: (a["name"] or "").casefold()),
    }


def choose(db, request, user, user_id):
    """Pick (or clear, with None) the inaugurating user. Choosing again re-arms the ceremony."""
    chosen = None
    if user_id:
        chosen = db.get(User, user_id)
        if not chosen or chosen.organization_id != user.organization_id or not chosen.is_active:
            raise HTTPException(422, "Choose an active user")
    row = _row(db, user.organization_id)
    if not row:
        row = PortalInauguration(organization_id=user.organization_id)
        db.add(row)
    old = {"user_id": row.user_id, "inaugurated_at": row.inaugurated_at}
    row.user_id = chosen.id if chosen else None
    row.selected_by = user.id
    row.selected_at = datetime.now(timezone.utc)
    row.inaugurated_at = None
    db.flush()
    record(db, request, user, "portal.inauguration_user_set", chosen or user, old=old,
           new={"user_id": row.user_id})
    return status(db, user)


def complete(db, request, user):
    """Called by the chosen user's browser after the ceremony has played."""
    row = _row(db, user.organization_id)
    if not row or row.user_id != user.id:
        raise HTTPException(403, "You were not chosen to inaugurate the portal")
    if not row.inaugurated_at:
        row.inaugurated_at = datetime.now(timezone.utc)
        db.flush()
        record(db, request, user, "portal.inaugurated", user, new={"inaugurated_at": row.inaugurated_at})
    return {"inaugurated_at": row.inaugurated_at}
