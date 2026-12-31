from datetime import timedelta
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy import select, or_, false
from sqlalchemy.orm import Session
import jwt
from app.db.session import get_db
from app.db.base import utcnow
from app.core.config import settings
from app.core.security import aware
from app.models import User, Employee, AuthSession, Organization

bearer = HTTPBearer(auto_error=False)


def current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db, scope="function"),
):
    if not credentials:
        raise HTTPException(401, "Sign in to continue")
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings().jwt_secret,
            algorithms=["HS256"],
            issuer="kpa-api",
            audience="kpa-web",
            options={"require": ["sub", "sid", "exp", "iat"]},
        )
    except jwt.PyJWTError:
        raise HTTPException(401, "Session expired. Please sign in again")
    session = db.get(AuthSession, payload["sid"])
    if (
        not session
        or session.revoked
        or session.user_id != payload["sub"]
        or aware(session.expires_at) <= utcnow()
        or aware(session.last_seen_at)
        + timedelta(minutes=settings().session_idle_minutes)
        <= utcnow()
    ):
        raise HTTPException(401, "Session expired. Please sign in again")
    user = db.get(User, payload["sub"])
    if (
        not user
        or not user.is_active
        or (not user.is_super_admin and not db.get(Organization, user.organization_id).is_active)
    ):
        raise HTTPException(401, "Account unavailable")
    if user.employee_id:
        employee = db.get(Employee, user.employee_id)
        if employee.status not in ("Active", "Transferred"):
            raise HTTPException(401, "Account unavailable")
    # A Super Admin support session acting as this user: every audit row is tagged with it.
    request.state.support_session_id = session.support_session_id
    if session.support_session_id and request.url.path in ("/api/v1/auth/change-password", "/api/v1/auth/logout-all"):
        raise HTTPException(403, "Not allowed during support access")
    # Company status, subscription, module switches and Company Admin controls.
    path = request.url.path
    from app.services.auth import tv_only
    if tv_only(user):
        allowed = (path in ('/api/v1/auth/me', '/api/v1/auth/logout', '/api/v1/auth/logout-all',
                            '/api/v1/monitoring/admin/corridor-tv', '/api/v1/monitoring/admin/corridor-tv/audio', '/api/v1/monitoring/admin/corridor-tv/character', '/api/v1/monitoring/display-unit/progress')
                   and (not path.startswith('/api/v1/monitoring/') or request.method == 'GET'))
        if not allowed:
            raise HTTPException(403, 'This account is limited to Display Unit')
    if not user.is_super_admin and path != "/api/v1/auth/logout":
        from app.services.tenancy import company_block_reason, check_request
        reason = company_block_reason(db.get(Organization, user.organization_id))
        if reason:
            raise HTTPException(403, reason)
        if not path.startswith("/api/v1/auth/"):
            check_request(db, user, request.method, path.removeprefix("/api/v1"))
    if user.must_change_password and not request.url.path.startswith("/api/v1/auth/"):
        raise HTTPException(403, "Change your initial password to continue")
    # Self-scoped accounts use only the employee workspace. Enforce this at
    # the API boundary as well as on every performance record lookup.
    if not user.is_super_admin and not tv_only(user) and all(g.scope == "self" or g.role.name == "Employee" for g in user.grants) and not derived_scopes(user):
        path = request.url.path
        # Project Monitoring permissions may be granted on a self-scoped role.
        monitoring = path.startswith("/api/v1/monitoring/") and any(
            p.permission.code.startswith("pm.") for g in user.grants for p in g.role.permissions)
        monitoring = monitoring or (user.display_unit and path in (
            "/api/v1/monitoring/admin/corridor-tv", "/api/v1/monitoring/admin/corridor-tv/audio", "/api/v1/monitoring/admin/corridor-tv/character", "/api/v1/monitoring/display-unit/progress"))
        # Project MM decides its own access (PROJECTS-COMML staff and roles with A/T Register rights).
        mm = path.startswith("/api/v1/mm/") or path.startswith("/api/v1/home/")
        # Custom tables decide access per table (Custom Table Builder permission grid).
        mm = mm or path.startswith("/api/v1/custom-tables")
        if not (path.startswith("/api/v1/auth/") or path.startswith("/api/v1/performance/") or monitoring or mm):
            raise HTTPException(403, "Use your personal KPA workspace")
    session.last_seen_at = utcnow()
    request.state.user_id = user.id
    request.state.session_id = session.id
    return user


ALL_SCOPES = {"organization", "department", "reports", "self"}
# Rights that follow from a person's place in the published Organisation Structure, so no
# "Reporting Officer" role is needed: anyone with direct reports reviews and sees them, and a
# Department Head reviews and sees their department.
DERIVED_PERMISSIONS = {"performance.view", "performance.approve", "employee.view"}


def derived_scopes(user):
    """{'reports'} for a reporting officer, plus 'department' for a Department Head.
    Worked out once per request and kept on the user object."""
    cached = getattr(user, "_derived_scopes", None)
    if cached is not None:
        return cached
    result = set()
    if user.employee_id and not getattr(user, "is_super_admin", False):
        from sqlalchemy.orm import object_session
        db = object_session(user)
        if db is not None:
            try:
                from app.services.reporting import has_direct_reports, headed_department
                if has_direct_reports(db, user, user.employee_id):
                    result.add("reports")
                if headed_department(db, user)[1] is not None:
                    result.add("department")
            except Exception:  # never let a chart lookup break sign-in
                result = set()
    try:
        user._derived_scopes = result
    except AttributeError:
        pass
    return result


def scopes(user, permission):
    if getattr(user, "is_super_admin", False):
        return set(ALL_SCOPES)  # Super Admin can do anything
    granted = {
        g.scope
        for g in user.grants
        if any(p.permission.code == permission for p in g.role.permissions)
    }
    if permission in DERIVED_PERMISSIONS:
        granted |= derived_scopes(user)
    return granted


def require(permission, organization=False):
    def dependency(user: User = Depends(current_user)):
        grants = scopes(user, permission)
        if not grants or (organization and "organization" not in grants):
            raise HTTPException(403, "You do not have permission for this action")
        return user

    return dependency


def employee_filter(db, user, permission="employee.view"):
    access = scopes(user, permission)
    own = db.get(Employee, user.employee_id) if user.employee_id else None
    clauses = []
    if "organization" in access:
        clauses.append(Employee.organization_id == user.organization_id)
    if own:
        if "self" in access:
            clauses.append(Employee.id == own.id)
        if "reports" in access:
            from app.services.reporting import reports_filter
            clauses.append(reports_filter(db, user, own.id))
        if "department" in access and own.department_id:
            clauses.append(Employee.department_id == own.department_id)
    return (
        (Employee.deleted_at.is_(None))
        & (Employee.organization_id == user.organization_id)
        & or_(*(clauses or [false()]))
    )


def scoped_employee(db, user, employee_id, permission="employee.view"):
    employee = db.scalar(
        select(Employee).where(
            Employee.id == employee_id, employee_filter(db, user, permission)
        )
    )
    if not employee:
        raise HTTPException(404, "Employee not found")
    return employee


def personal_kpa_role(role):
    """Name-only custom KPA roles may only be granted self access."""
    return role.organization_id is not None and {p.permission.code for p in role.permissions} == {'performance.view', 'performance.manage'}
