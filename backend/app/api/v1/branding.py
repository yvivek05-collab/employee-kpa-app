"""Company branding, white-label footer, branding approval, and Super Admin accounts.

* Public (no sign-in): GET /branding?company=CODE gives a company's sign-in page and
  app branding; without a code the first active company is used (single-company setups).
* Who may change branding: the platform Super Admin (any company), and the Company Admin
  when the Super Admin left "Branding configuration" on. In approval mode the Company
  Admin's change is stored as a request until the Super Admin approves it.
* "Powered by Sutradhar PM": full on Basic, smaller (placement chosen
  by the company) on Standard, removable only on Premium when the Super Admin made the
  company white-label eligible.
"""
import base64
import re
from typing import Literal
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from pydantic import Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.permissions import current_user, scopes
from app.core.security import hash_password
from app.core.config import settings
from app.models import Organization, PortalBranding, BrandingRequest, User
from app.schemas.foundation import Input
from app.services.audit import record
from app.api.v1.auth import ok, trusted_origin

router = APIRouter(tags=["Branding"])

DEFAULTS = {
    "organization_name": "Rourkela Steel Plant",
    "short_name": "SAIL RSP",
    "application_name": "Integrated Project Management & Performance",
}
TEXT_FIELDS = ["primary_color", "accent_color", "welcome_heading", "welcome_message", "support_email",
               "helpdesk", "privacy_url", "terms_url", "powered_by_placement"]
POWERED_BY = "Powered by Sutradhar PM"
IMAGES = {  # kind: (max bytes, allowed types)
    "logo": (1024 * 1024, ("image/png", "image/jpeg", "image/webp")),
    "favicon": (256 * 1024, ("image/png", "image/x-icon")),
    "login_image": (3 * 1024 * 1024, ("image/png", "image/jpeg", "image/webp")),
}
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
URL = re.compile(r"^https?://[^\s]{3,490}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def image_type(content: bytes):
    if content.startswith(b"\x89PNG"):
        return "image/png"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        return "image/webp"
    if content.startswith(b"\x00\x00\x01\x00"):
        return "image/x-icon"
    return None


def checked_image(kind, content):
    limit, allowed = IMAGES[kind]
    if len(content) > limit:
        raise HTTPException(413, f"The {kind.replace('_', ' ')} must be {limit // 1024} KB or smaller")
    media = image_type(content)
    if media not in allowed:
        raise HTTPException(415, "Use a " + ", ".join(t.split("/")[1].upper().replace("X-ICON", "ICO") for t in allowed) + " image")
    return media


def super_admin(user=Depends(current_user)):
    if not user.is_super_admin:
        raise HTTPException(403, "Only the Super Admin can do this")
    return user


@router.get("/admin/smtp")
def smtp_status(user=Depends(super_admin)):
    from app.services.mail import mail_settings
    cfg = mail_settings()
    return ok({"configured": bool(cfg.smtp_host), "host": cfg.smtp_host, "port": cfg.smtp_port,
               "security": cfg.smtp_security, "username": cfg.smtp_username, "sender": cfg.smtp_from,
               "password_set": bool(cfg.smtp_password), "test_recipient": user.email if user.email and "@" in user.email else None})


class SmtpConfig(Input):
    host: str = Field(min_length=1, max_length=253, pattern=r"^[A-Za-z0-9.-]+$")
    port: int = Field(ge=1, le=65535)
    security: Literal["starttls", "ssl"]
    username: str = Field(default="", max_length=254, pattern=r"^[^\r\n]*$")
    sender: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str | None = Field(default=None, max_length=1024, pattern=r"^[^\r\n]*$")


@router.put("/admin/smtp")
def smtp_save(body: SmtpConfig, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.services.mail import mail_settings, save_mail_settings
    if body.password and request.url.scheme != "https" and request.url.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise HTTPException(400, "Use HTTPS to enter the SMTP password securely")
    old = mail_settings()
    values = {"smtp_host": body.host.strip(), "smtp_port": body.port, "smtp_security": body.security,
              "smtp_username": body.username.strip(), "smtp_from": body.sender.strip(),
              "smtp_password": body.password if body.password else old.smtp_password}
    try:
        save_mail_settings(values)
    except OSError:
        raise HTTPException(503, "Could not save mail settings on the server")
    record(db, request, user, "admin.smtp_updated", user, new={"host": values["smtp_host"], "port": values["smtp_port"], "security": values["smtp_security"], "sender": values["smtp_from"], "password_changed": bool(body.password)})
    return ok(None, "Mail settings saved")


class SmtpTestInput(Input):
    recipient: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@router.post("/admin/smtp/test")
def smtp_test(body: SmtpTestInput, user=Depends(super_admin)):
    from email.message import EmailMessage
    import smtplib
    from app.services.mail import send_email, mail_settings
    cfg = mail_settings()
    if not cfg.smtp_host:
        raise HTTPException(422, "SMTP is not configured on the server")
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = cfg.smtp_from, body.recipient, "Sutradhar PM SMTP test"
    message.set_content("This is a test of the Sutradhar PM mail service.")
    try:
        send_email(message)
    except (OSError, smtplib.SMTPException, ValueError):
        raise HTTPException(503, "The test email could not be sent. Check the server settings and mail server connectivity.")
    return ok(None, "Test email sent")


def branding_editor(user=Depends(current_user)):
    """Super Admin, or this company's administrator (the Super Admin can switch the
    "Branding configuration" control off, which is also enforced in services/tenancy)."""
    if user.is_super_admin or "organization" in scopes(user, "admin.users"):
        return user
    raise HTTPException(403, "Only the Company Admin or the Super Admin can change branding")


def _organization(db, code=None):
    if code:
        org = db.scalar(select(Organization).where(func.lower(Organization.code) == code.strip().lower()))
        if org and org.status != "Archived":
            return org
        raise HTTPException(404, "Company not found")
    org = db.scalar(select(Organization).where(Organization.is_active.is_(True)).order_by(Organization.created_at))
    if not org:
        raise HTTPException(404, "Organisation not set up")
    return org


def _branding(db, organization_id, create=False):
    row = db.get(PortalBranding, organization_id)
    if not row and create:
        row = PortalBranding(organization_id=organization_id)
        db.add(row)
        db.flush()
    return row


def eligible_white_label(org):
    return org.plan == "Premium" and bool(org.white_label)


def powered_by(org, row):
    if eligible_white_label(org) and row is not None and row.hide_powered_by:
        return {"show": False}
    if org.plan == "Basic":
        return {"show": True, "text": POWERED_BY, "size": "full", "placement": "center"}
    return {"show": True, "text": POWERED_BY, "size": "small", "placement": (row.powered_by_placement if row else None) or "center"}


def _first_company(db):
    return db.scalar(select(Organization.id).where(Organization.is_active.is_(True)).order_by(Organization.created_at))


def _public(db, org):
    from app.services.mail import mail_settings
    row = _branding(db, org.id)
    version = int(row.updated_at.timestamp()) if row and row.updated_at else 0
    url = lambda kind: f"/api/v1/branding/{kind.replace('_', '-')}?company={org.code}&v={version}" if row and getattr(row, kind + "_media_type") else None
    # The original company keeps its original defaults (SAIL RSP names and logo); a new
    # client company starts with its own name and no logo until it is branded.
    legacy = org.id == _first_company(db)
    defaults = DEFAULTS if legacy else {"organization_name": org.name, "short_name": org.code, "application_name": "Integrated Project Management & Performance"}
    data = {k: (getattr(row, k, None) or v) for k, v in defaults.items()}
    data["legacy_default_logo"] = legacy
    data.update({k: (getattr(row, k, None) if row else None) for k in TEXT_FIELDS})
    data.update({
        "company_code": org.code,
        "logo_url": url("logo"), "favicon_url": url("favicon"), "login_image_url": url("login_image"),
        "custom_logo": bool(url("logo")),
        "powered_by": powered_by(org, row),
        "otp_available": bool(mail_settings().smtp_host),
        "password_reset_email": bool(mail_settings().smtp_host),
    })
    return data


@router.get("/branding")
def branding(company: str | None = Query(None, max_length=30), db: Session = Depends(get_db, scope="function")):
    """Branding for the sign-in page, sidebar and browser tab (no sign-in needed)."""
    return ok(_public(db, _organization(db, company)))


def _image(db, company, kind):
    row = _branding(db, _organization(db, company).id)
    content = getattr(row, kind) if row else None
    media = getattr(row, kind + "_media_type") if row else None
    if not content or not media:
        raise HTTPException(404, "No custom image")
    return Response(content, media_type=media, headers={
        "Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'"})


@router.get("/branding/logo")
def branding_logo(company: str | None = Query(None, max_length=30), db: Session = Depends(get_db, scope="function")):
    return _image(db, company, "logo")


@router.get("/branding/favicon")
def branding_favicon(company: str | None = Query(None, max_length=30), db: Session = Depends(get_db, scope="function")):
    return _image(db, company, "favicon")


@router.get("/branding/login-image")
def branding_login_image(company: str | None = Query(None, max_length=30), db: Session = Depends(get_db, scope="function")):
    return _image(db, company, "login_image")


class BrandingInput(Input):
    organization_name: str = Field(min_length=2, max_length=120)
    short_name: str = Field(min_length=2, max_length=60)
    application_name: str = Field(min_length=2, max_length=120)
    primary_color: str | None = None
    accent_color: str | None = None
    welcome_heading: str | None = Field(default=None, max_length=160)
    welcome_message: str | None = Field(default=None, max_length=400)
    support_email: str | None = Field(default=None, max_length=254)
    helpdesk: str | None = Field(default=None, max_length=200)
    privacy_url: str | None = Field(default=None, max_length=500)
    terms_url: str | None = Field(default=None, max_length=500)
    powered_by_placement: str | None = None
    hide_powered_by: bool | None = None
    # Images as data URLs: omitted = keep, "" = remove, "data:image/...;base64,..." = new.
    logo: str | None = Field(default=None, max_length=6_000_000)
    favicon: str | None = Field(default=None, max_length=6_000_000)
    login_image: str | None = Field(default=None, max_length=6_000_000)


def validated(org, data: BrandingInput):
    """Check the form; returns (text values, images {kind: (bytes, type) | 'remove'})."""
    values = {k: getattr(data, k).strip() for k in DEFAULTS}
    for key in TEXT_FIELDS:
        value = getattr(data, key)
        values[key] = value.strip() if isinstance(value, str) and value.strip() else None
    for key in ("primary_color", "accent_color"):
        if values[key] and not COLOR.fullmatch(values[key]):
            raise HTTPException(422, "Colours must be written like #1B4F9C")
    for key in ("privacy_url", "terms_url"):
        if values[key] and not URL.fullmatch(values[key]):
            raise HTTPException(422, "Links must start with http:// or https://")
    if values["support_email"] and not EMAIL.fullmatch(values["support_email"]):
        raise HTTPException(422, "Enter a valid support email")
    if values["powered_by_placement"] not in (None, "left", "center", "right"):
        raise HTTPException(422, "Placement must be left, center or right")
    hide = bool(data.hide_powered_by)
    if hide and not eligible_white_label(org):
        raise HTTPException(422, "Removing the Powered-by footer needs the Premium plan and white-label eligibility from the platform administrator")
    values["hide_powered_by"] = hide
    images = {}
    for kind in IMAGES:
        raw = getattr(data, kind)
        if raw is None:
            continue
        if raw == "":
            images[kind] = "remove"
            continue
        match = re.fullmatch(r"data:[\w/+.-]+;base64,([A-Za-z0-9+/=\s]+)", raw)
        if not match:
            raise HTTPException(422, f"The {kind.replace('_', ' ')} could not be read")
        content = base64.b64decode(match.group(1))
        images[kind] = (content, checked_image(kind, content))
    return values, images


def apply_branding(db, org, values, images, user):
    row = _branding(db, org.id, create=True)
    for key, value in values.items():
        setattr(row, key, value)
    for kind, image in images.items():
        if image == "remove":
            setattr(row, kind, None)
            setattr(row, kind + "_media_type", None)
        else:
            setattr(row, kind, image[0])
            setattr(row, kind + "_media_type", image[1])
    row.updated_by, row.updated_at = user.id, datetime.now(timezone.utc)
    db.flush()


def needs_approval(org, user):
    return bool(org.branding_approval) and not user.is_super_admin


def submit_request(db, request, org, values, images, user):
    """Store a Company Admin's change for Super Admin approval (replaces an open one)."""
    for old in db.scalars(select(BrandingRequest).where(BrandingRequest.organization_id == org.id, BrandingRequest.status == "Pending")):
        old.status, old.decided_at, old.remarks = "Withdrawn", datetime.now(timezone.utc), "Replaced by a newer request"
    data = {"values": values, "images": {k: ("remove" if v == "remove" else v[1]) for k, v in images.items()}}
    req = BrandingRequest(organization_id=org.id, submitted_by=user.id, data=data,
                          **{k: v[0] for k, v in images.items() if v != "remove"})
    db.add(req)
    db.flush()
    record(db, request, user, "branding.submitted_for_approval", req, new=data)
    from app.services.tenancy import notify
    notify(db, None, "platform", "branding_request", "Branding approval requested",
           f"{org.name} submitted a branding change for approval.", once_per_day=False)
    return req


def settings_view(db, org):
    row = _branding(db, org.id)
    pending = db.scalar(select(BrandingRequest).where(BrandingRequest.organization_id == org.id, BrandingRequest.status == "Pending").order_by(BrandingRequest.submitted_at.desc()))
    last = db.scalar(select(BrandingRequest).where(BrandingRequest.organization_id == org.id, BrandingRequest.status.in_(("Approved", "Rejected"))).order_by(BrandingRequest.decided_at.desc()))
    data = _public(db, org)
    data.update({
        "hide_powered_by": bool(row and row.hide_powered_by),
        "approval_required": bool(org.branding_approval), "plan": org.plan,
        "white_label_allowed": eligible_white_label(org),
        "pending": {"id": pending.id, "submitted_at": pending.submitted_at, "data": pending.data} if pending else None,
        "last_decision": {"status": last.status, "decided_at": last.decided_at, "remarks": last.remarks} if last else None,
    })
    return data


def save(db, request, user, org, data: BrandingInput):
    values, images = validated(org, data)
    if needs_approval(org, user):
        req = submit_request(db, request, org, values, images, user)
        return {**settings_view(db, org), "status": "pending", "request_id": req.id}
    old = {k: getattr(_branding(db, org.id), k, None) for k in list(DEFAULTS) + TEXT_FIELDS} if _branding(db, org.id) else None
    apply_branding(db, org, values, images, user)
    record(db, request, user, "branding.updated", org, old=old,
           new={**values, "images": {k: ("removed" if v == "remove" else v[1]) for k, v in images.items()}})
    return {**settings_view(db, org), "status": "applied"}


@router.get("/branding/settings")
def branding_settings(user=Depends(branding_editor), db: Session = Depends(get_db, scope="function")):
    return ok(settings_view(db, db.get(Organization, user.organization_id)))


@router.put("/branding", dependencies=[Depends(trusted_origin)])
def update_branding(data: BrandingInput, request: Request, user=Depends(branding_editor), db: Session = Depends(get_db, scope="function")):
    return ok(save(db, request, user, db.get(Organization, user.organization_id), data))


@router.delete("/branding/request", dependencies=[Depends(trusted_origin)])
def withdraw_request(request: Request, user=Depends(branding_editor), db: Session = Depends(get_db, scope="function")):
    pending = db.scalar(select(BrandingRequest).where(BrandingRequest.organization_id == user.organization_id, BrandingRequest.status == "Pending"))
    if not pending:
        raise HTTPException(404, "There is no pending branding request")
    pending.status, pending.decided_at, pending.remarks = "Withdrawn", datetime.now(timezone.utc), "Withdrawn by the Company Admin"
    db.flush()
    record(db, request, user, "branding.request_withdrawn", pending)
    return ok({"withdrawn": pending.id})


def _raw_image(kind, content, request, user, db):
    org = db.get(Organization, user.organization_id)
    media = checked_image(kind, content) if content else None
    images = {kind: (content, media)} if content else {kind: "remove"}
    row = _branding(db, org.id)
    values = {k: (getattr(row, k, None) or v) for k, v in DEFAULTS.items()}
    values.update({k: getattr(row, k, None) if row else None for k in TEXT_FIELDS})
    values["hide_powered_by"] = bool(row and row.hide_powered_by)
    if needs_approval(org, user):
        submit_request(db, request, org, values, images, user)
        return ok({**settings_view(db, org), "status": "pending"})
    apply_branding(db, org, values, images, user)
    record(db, request, user, f"branding.{kind}_{'changed' if content else 'reset'}", org, new={"bytes": len(content or b""), "type": media})
    return ok({**_public(db, org), "status": "applied"})


@router.put("/branding/logo", dependencies=[Depends(trusted_origin)])
async def upload_logo(request: Request, user=Depends(branding_editor), db: Session = Depends(get_db, scope="function")):
    content = await request.body()
    if not content:
        raise HTTPException(422, "Choose a logo image")
    return _raw_image("logo", content, request, user, db)


@router.delete("/branding/logo", dependencies=[Depends(trusted_origin)])
def reset_logo(request: Request, user=Depends(branding_editor), db: Session = Depends(get_db, scope="function")):
    return _raw_image("logo", b"", request, user, db)


# ---- Super Admin: any company's branding and approval requests ----

def _company(db, key):
    org = db.get(Organization, key)
    if not org:
        raise HTTPException(404, "Company not found")
    return org


@router.get("/platform/companies/{key}/branding")
def company_branding(key: str, user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    return ok(settings_view(db, _company(db, key)))


@router.put("/platform/companies/{key}/branding", dependencies=[Depends(trusted_origin)])
def set_company_branding(key: str, data: BrandingInput, request: Request, user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    return ok(save(db, request, user, _company(db, key), data))


@router.get("/platform/branding-requests")
def branding_requests(status: str = "Pending", user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    rows = db.scalars(select(BrandingRequest).where(BrandingRequest.status == status).order_by(BrandingRequest.submitted_at.desc()).limit(200))
    result = []
    for r in rows:
        org, who = db.get(Organization, r.organization_id), db.get(User, r.submitted_by)
        result.append({"id": r.id, "company_id": org.id, "company": org.name, "code": org.code, "submitted_by": who.full_name if who else "",
                       "submitted_at": r.submitted_at, "data": r.data, "status": r.status, "remarks": r.remarks})
    return ok(result)


@router.get("/platform/branding-requests/{key}/image/{kind}")
def branding_request_image(key: str, kind: str, user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    req = db.get(BrandingRequest, key)
    if not req or kind not in IMAGES or not getattr(req, kind):
        raise HTTPException(404, "No image in this request")
    return Response(getattr(req, kind), media_type=req.data["images"][kind], headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'"})


class DecisionInput(Input):
    approve: bool
    remarks: str = Field(default="", max_length=2000)


@router.post("/platform/branding-requests/{key}/decision", dependencies=[Depends(trusted_origin)])
def decide_branding(key: str, data: DecisionInput, request: Request, user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    req = db.get(BrandingRequest, key)
    if not req or req.status != "Pending":
        raise HTTPException(404, "Pending request not found")
    if not data.approve and len(data.remarks.strip()) < 3:
        raise HTTPException(422, "Give a reason for rejecting the request")
    org = db.get(Organization, req.organization_id)
    if data.approve:
        images = {k: ("remove" if v == "remove" else (getattr(req, k), v)) for k, v in req.data.get("images", {}).items()}
        values = dict(req.data["values"])
        if values.get("hide_powered_by") and not eligible_white_label(org):
            values["hide_powered_by"] = False  # eligibility was withdrawn after submission
        apply_branding(db, org, values, images, user)
    req.status, req.decided_by, req.decided_at, req.remarks = ("Approved" if data.approve else "Rejected"), user.id, datetime.now(timezone.utc), data.remarks.strip() or None
    db.flush()
    from app.api.v1.platform import audit
    audit(db, request, user, org, "branding.request_" + ("approved" if data.approve else "rejected"), new={"request_id": req.id, "remarks": req.remarks})
    from app.services.tenancy import notify
    notify(db, org.id, "company_admin", "branding_decision", "Branding " + ("approved" if data.approve else "rejected"),
           "Your branding change was " + ("approved and is now live." if data.approve else f"rejected. Reason: {req.remarks}"), once_per_day=False)
    return ok({"id": req.id, "status": req.status})


# ---- Super Admin accounts -------------------------------------------------

LOGIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{2,59}$")


def _supers(db, organization_id):
    return list(db.scalars(select(User).where(User.organization_id == organization_id, User.is_super_admin.is_(True))))


@router.get("/super-admins")
def super_admins(user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    return ok({
        "accounts": [
            {"id": u.id, "login": u.email, "name": u.full_name, "active": u.is_active,
             "you": u.id == user.id, "owner": bool(u.is_owner)}
            for u in _supers(db, user.organization_id)
        ],
    })


class SuperAdminLoginInput(Input):
    login: str = Field(min_length=3, max_length=60)
    current_password: str = Field(min_length=1, max_length=256)


@router.put("/super-admins/{key}/login", dependencies=[Depends(trusted_origin)])
def change_super_admin_login(key: str, data: SuperAdminLoginInput, request: Request, user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    """Change a Super Admin's login (user) ID. The acting Super Admin confirms with their
    own password. Only the software owner may change the owner's login ID. Another
    account's sessions are signed out so they sign in again with the new ID."""
    from app.core.security import check_password

    account = db.get(User, key)
    if not account or account.organization_id != user.organization_id or not account.is_super_admin:
        raise HTTPException(404, "Super Admin not found")
    if account.is_owner and account.id != user.id:
        raise HTTPException(403, "Only the software owner can change the owner's login ID")
    if not check_password(data.current_password, user.password_hash):
        raise HTTPException(403, "Your password is not correct")
    login = data.login.strip()
    if not LOGIN.fullmatch(login):
        raise HTTPException(422, "Login: 3–60 letters, digits, dot, dash, underscore or @")
    if login.lower() == (account.email or "").lower():
        raise HTTPException(409, "That is already the login ID")
    if db.scalar(select(User.id).where(func.lower(User.email) == login.lower(), User.id != account.id)):
        raise HTTPException(409, "That login is already used by another account")
    old = account.email
    account.email = login.lower()
    account.updated_by = user.id
    if account.id != user.id:
        from app.services import auth as auth_service
        auth_service.revoke_all(db, account)
    db.flush()
    record(db, request, user, "security.super_admin_login_changed", account, old={"login": old}, new={"login": account.email})
    return ok({"id": account.id, "login": account.email})


class SuperAdminInput(Input):
    login: str = Field(min_length=3, max_length=60)
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=1, max_length=256)


@router.post("/super-admins", status_code=201, dependencies=[Depends(trusted_origin)])
def create_super_admin(data: SuperAdminInput, request: Request, user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    login = data.login.strip()
    if not LOGIN.fullmatch(login):
        raise HTTPException(422, "Login: 3–60 letters, digits, dot, dash, underscore or @")
    if db.scalar(select(User.id).where(func.lower(User.email) == login.lower())):
        raise HTTPException(409, "That login is already used by another account")
    account = User(
        organization_id=user.organization_id,
        email=login.lower(),
        full_name=data.full_name.strip(),
        password_hash=hash_password(data.password),  # enforces the password policy
        is_super_admin=True,
        is_active=True,
        must_change_password=False,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(account)
    db.flush()
    record(db, request, user, "security.super_admin_created", account, new={"login": account.email, "name": account.full_name})
    return ok({"id": account.id, "login": account.email, "name": account.full_name})


@router.delete("/super-admins/{key}", dependencies=[Depends(trusted_origin)])
def remove_super_admin(key: str, request: Request, user=Depends(super_admin), db: Session = Depends(get_db, scope="function")):
    account = db.get(User, key)
    if not account or account.organization_id != user.organization_id or not account.is_super_admin:
        raise HTTPException(404, "Super Admin not found")
    if account.id == user.id:
        raise HTTPException(409, "You cannot remove your own Super Admin account")
    if account.is_owner:
        raise HTTPException(409, "The software owner account cannot be removed")
    account.is_super_admin = False
    account.is_active = False
    account.updated_by = user.id
    from app.services import auth as auth_service
    auth_service.revoke_all(db, account)
    db.flush()
    record(db, request, user, "security.super_admin_removed", account, old={"login": account.email})
    return ok({"removed": account.id})
