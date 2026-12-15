from fastapi import APIRouter, Depends, Request, Response, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.permissions import current_user
from app.core.config import settings
from app.core.security import check_password, hash_password
from app.schemas.foundation import Login, EmailInput, ResetInput, ChangePassword, OtpRequest, OtpVerify
from app.services import auth, inauguration
from app.services.audit import record
from app.models import AuthSession

router = APIRouter(prefix="/auth", tags=["Authentication"])


def ok(data=None, message="Success"):
    return {"success": True, "message": message, "data": data}


def trusted_origin(request: Request):
    if request.headers.get("origin") not in settings().cors_origins:
        raise HTTPException(403, "Untrusted request origin")


def cookie(response, raw):
    response.set_cookie(
        "kpa_refresh",
        raw,
        httponly=True,
        secure=settings().cookie_secure,
        samesite="strict",
        path="/api/v1/auth",
        max_age=settings().refresh_token_expire_days * 86400,
    )


@router.post("/login", dependencies=[Depends(trusted_origin)])
def login(
    data: Login, request: Request, response: Response, db: Session = Depends(get_db, scope="function")
):
    result, raw = auth.login(db, request, data)
    cookie(response, raw)
    return ok(result)


@router.get("/captcha")
def captcha_challenge():
    """A new security-check image (shown after repeated failed sign-ins)."""
    from app.services import captcha
    return ok(captcha.new())


@router.post("/otp/request", dependencies=[Depends(trusted_origin)])
def otp_request(data: OtpRequest, request: Request, db: Session = Depends(get_db, scope="function")):
    auth.request_otp(db, request, data)
    return ok(message="If the account has an email address, a sign-in code has been sent to it.")


@router.post("/otp/verify", dependencies=[Depends(trusted_origin)])
def otp_verify(data: OtpVerify, request: Request, response: Response, db: Session = Depends(get_db, scope="function")):
    result, raw = auth.verify_otp(db, request, data)
    cookie(response, raw)
    return ok(result)


@router.post("/refresh", dependencies=[Depends(trusted_origin)])
def refresh(request: Request, response: Response, db: Session = Depends(get_db, scope="function")):
    result, raw = auth.refresh(db, request, request.cookies.get("kpa_refresh", ""))
    cookie(response, raw)
    return ok(result)


@router.get("/me")
def me(request: Request, user=Depends(current_user)):
    from sqlalchemy.orm import object_session
    from app.services.reporting import headed_department
    structure, department = headed_department(object_session(user), user)
    permissions = sorted(
        {p.permission.code for g in user.grants for p in g.role.permissions}
    )
    grants = [
        {
            "role": g.role.name,
            "scope": g.scope,
            "permissions": [p.permission.code for p in g.role.permissions],
        }
        for g in user.grants
    ]
    if user.is_super_admin:
        # Every permission, organisation-wide.
        from app.models import Permission
        permissions = sorted(set(object_session(user).scalars(select(Permission.code))) | {"branding.manage"})
        grants.append({"role": "Super Admin", "scope": "organization", "permissions": permissions})
    else:
        # Authority that follows from the Organisation Structure (no role is assigned for it).
        from app.core.permissions import derived_scopes, DERIVED_PERMISSIONS
        from app.services.structure import is_structure_approver
        derived = derived_scopes(user)
        if "reports" in derived:
            grants.append({"role": "Reporting Officer (Organisation Structure)", "scope": "reports", "permissions": sorted(DERIVED_PERMISSIONS)})
        if "department" in derived:
            grants.append({"role": "Department Head (Organisation Structure)", "scope": "department", "permissions": sorted(DERIVED_PERMISSIONS)})
        if is_structure_approver(object_session(user), user):
            grants.append({"role": "Structure Approver", "scope": "organization", "permissions": ["structure.approve"]})
        permissions = sorted(set(permissions) | {p for g in grants for p in g["permissions"]})
    return ok(
        {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "organization_id": user.organization_id,
            "employee_id": user.employee_id,
            "show_dashboard": user.show_dashboard,
            "display_unit": user.display_unit,
            "tv_only": __import__('app.services.auth', fromlist=['tv_only']).tv_only(user),
            "show_reports": user.show_reports,
            "must_change_password": user.must_change_password,
            # Chosen by an administrator to inaugurate the portal, not yet done.
            "inaugurate": inauguration.pending_for(object_session(user), user),
            "inauguration_voice": inauguration.voice_settings(object_session(user), user.organization_id) if inauguration.pending_for(object_session(user), user) else None,
            # Organisation Structure create / edit right (Admin or nominated Structure Editor).
            # Menu pages (tabs) Admin restricted to other roles (Module Access → Page visibility).
            "hidden_pages": __import__("app.api.v1.home", fromlist=["hidden_pages"]).hidden_pages(object_session(user), user),
            # Project Manager / planning access: CAPEX and S-Curve on own projects (Project Monitoring).
            "pm_planner": __import__("app.api.v1.home", fromlist=["is_planner"]).is_planner(object_session(user), user),
            "structure_editor": __import__("app.services.structure", fromlist=["is_structure_admin"]).is_structure_admin(user),
            "department_head": bool(department) or any(g.role.name.casefold() in ('department head', 'head of department') for g in user.grants),
            "employee_number": employee.employee_number if (employee := user_employee(user)) else None,
            "designation": employee_designation(employee) if employee else None,
            "permissions": permissions,
            "super_admin": user.is_super_admin,
            "grants": grants,
            # Module switches and Company Admin controls set by the platform Super Admin.
            "company": company_info(object_session(user), user),
            # Super Admin support access in progress (shown as a banner).
            "support": support_info(object_session(user), request),
        }
    )


@router.post("/inaugurated", dependencies=[Depends(trusted_origin)])
def inaugurated(request: Request, user=Depends(current_user), db: Session = Depends(get_db, scope="function")):
    """The chosen user's portal has played the inauguration; record it once."""
    return ok(inauguration.complete(db, request, user))


def company_info(db, user):
    from app.models import Organization
    from app.services import tenancy
    org = db.get(Organization, user.organization_id)
    info = tenancy.company_summary(db, org)
    if user.is_super_admin:  # the platform Super Admin is never restricted
        info["modules"] = {k: True for k in info["modules"]}
        info["admin_permissions"] = {k: True for k in info["admin_permissions"]}
    return info


def user_employee(user):
    from sqlalchemy.orm import object_session
    from app.models import Employee
    return object_session(user).get(Employee, user.employee_id) if user.employee_id else None


def employee_designation(employee):
    from sqlalchemy.orm import object_session
    from app.models import OrganizationNode
    node=object_session(employee).get(OrganizationNode, employee.designation_id) if employee.designation_id else None
    return node.name if node else None


@router.post("/logout", dependencies=[Depends(trusted_origin)])
def logout(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db, scope="function"),
):
    session = db.get(AuthSession, request.state.session_id)
    session.revoked = True
    if session.support_session_id:
        from app.services import support
        support.end(db, request, session)
    record(db, request, user, "auth.logout", session)
    response.delete_cookie("kpa_refresh", path="/api/v1/auth")
    return ok()


@router.post("/logout-all", dependencies=[Depends(trusted_origin)])
def logout_all(
    request: Request,
    response: Response,
    user=Depends(current_user),
    db: Session = Depends(get_db, scope="function"),
):
    auth.revoke_all(db, user)
    record(db, request, user, "auth.logout_all", user)
    response.delete_cookie("kpa_refresh", path="/api/v1/auth")
    return ok()


@router.post("/forgot-password", dependencies=[Depends(trusted_origin)])
def forgot(data: EmailInput, request: Request, db: Session = Depends(get_db, scope="function")):
    auth.forgot(db, request, data.email)
    return ok(message="If an active account exists, a reset link has been sent")


@router.post("/reset-password", dependencies=[Depends(trusted_origin)])
def reset(data: ResetInput, request: Request, db: Session = Depends(get_db, scope="function")):
    auth.reset(db, request, data.token, data.password)
    return ok(message="Password reset. Please sign in")


@router.post("/change-password")
def change(
    data: ChangePassword,
    request: Request,
    user=Depends(current_user),
    db: Session = Depends(get_db, scope="function"),
):
    if not check_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    if check_password(data.password, user.password_hash):
        raise HTTPException(422, "Choose a password different from the current one")
    user.password_hash = hash_password(data.password)
    user.must_change_password = False
    auth.revoke_all(db, user)
    record(db, request, user, "auth.password_changed", user)
    return ok(message="Password changed. Please sign in again")


def support_info(db, request):
    """Details of the support session this request uses, or None."""
    from app.services import support
    sid = getattr(request.state, "session_id", None)
    return support.active_info(db, db.get(AuthSession, sid)) if sid else None


@router.post("/support/end", dependencies=[Depends(trusted_origin)])
def end_support(request: Request, response: Response, user=Depends(current_user), db: Session = Depends(get_db, scope="function")):
    """End the Super Admin support session in use (also ends on sign-out or after 60 minutes)."""
    from app.services import support
    session = db.get(AuthSession, request.state.session_id)
    if not session or not session.support_session_id:
        raise HTTPException(409, "This is not a support session")
    support.end(db, request, session)
    response.delete_cookie("kpa_refresh", path="/api/v1/auth")
    return ok(message="Support session ended. Sign in again with your own account.")
