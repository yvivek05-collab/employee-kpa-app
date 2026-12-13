"""Platform Super Admin: companies, their status, subscription, limits, module switches
and Company Admin controls. Only users with is_super_admin may call these endpoints.
Every change is audited in the affected company's audit log."""
from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Query, Response
from fastapi.encoders import jsonable_encoder
from pydantic import Field, model_validator
from sqlalchemy import select, func
from app.api.v1.auth import ok, trusted_origin
from app.core.permissions import current_user
from app.db.session import get_db
from app.models import Organization, AuditLog, Notification, User
from app.schemas.foundation import Input
from app.services import tenancy

router = APIRouter(prefix="/platform", tags=["Platform Super Admin"])


def super_admin(user=Depends(current_user)):
    if not user.is_super_admin:
        raise HTTPException(403, "Only the platform Super Admin can do this")
    return user


def audit(db, request, user, company, action, old=None, new=None):
    """Platform actions are recorded in the affected company's audit log."""
    from app.services.audit import add
    add(db, request, company.id, user.id, action, "Organization", company.id, old, new)


def summary(db, company):
    data = tenancy.company_summary(db, company)
    data["is_active"] = company.is_active
    data["timezone"] = company.timezone
    data["users"] = db.scalar(select(func.count()).select_from(User).where(User.organization_id == company.id, User.is_active.is_(True))) or 0
    data["version"] = company.version
    from app.services.evidence_rules import permitted
    data["evidence_formats"] = sorted(permitted(company))
    data["branding_approval"] = bool(company.branding_approval)
    from app.services.backups import backup_settings
    data["backup_settings"] = backup_settings(company)
    return data


def company(db, key):
    row = db.get(Organization, key)
    if not row:
        raise HTTPException(404, "Company not found")
    return row


class BackupSettings(Input):
    link_hours: int = Field(ge=1, le=720)
    retention_days: int = Field(ge=1, le=365)
    password_required: bool = False


class Settings(Input):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    plan: Literal["Basic", "Standard", "Premium"] | None = None
    subscription_start: date | None = None
    subscription_end: date | None = None
    renewal_status: Literal["Auto", "Manual", "Not renewing"] | None = None
    grace_days: int | None = Field(default=None, ge=0, le=365)
    user_limit: int | None = Field(default=None, ge=0, le=1_000_000)
    storage_quota_mb: int | None = Field(default=None, ge=0, le=100_000_000)
    modules: dict[str, bool] | None = None
    admin_permissions: dict[str, bool] | None = None
    white_label: bool | None = None
    # Evidence formats permitted to the company; the Company Admin can enable only these.
    evidence_formats: list[str] | None = None
    # Branding changes by the Company Admin need Super Admin approval.
    branding_approval: bool | None = None
    # Evidence backups: download link period, retention and whether a ZIP password is required.
    backup_settings: BackupSettings | None = None
    version: int = Field(ge=1)

    @model_validator(mode="after")
    def valid(self):
        if self.subscription_start and self.subscription_end and self.subscription_end < self.subscription_start:
            raise ValueError("Subscription expiry cannot be before its start")
        for field, catalog in (("modules", tenancy.MODULES), ("admin_permissions", tenancy.ADMIN_PERMISSIONS)):
            unknown = set(getattr(self, field) or {}) - set(catalog)
            if unknown:
                raise ValueError(f"Unknown {field}: {', '.join(sorted(unknown))}")
        from app.services.evidence_rules import EXTENSIONS
        if self.evidence_formats is not None:
            if not self.evidence_formats or set(self.evidence_formats) - set(EXTENSIONS):
                raise ValueError("Choose evidence formats from: " + ", ".join(sorted(EXTENSIONS)))
        return self


class CompanyInput(Settings):
    code: str = Field(min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=160)
    timezone: str = "Asia/Kolkata"
    version: int | None = None


class StatusInput(Input):
    action: Literal["activate", "suspend", "reactivate", "archive"]
    reason: str = Field(min_length=3, max_length=2000)


@router.get("/catalog")
def catalog(user=Depends(super_admin)):
    from app.services.evidence_rules import CATALOG
    formats = {k: {"label": v["label"], "extensions": sorted(v["extensions"])} for k, v in CATALOG.items()}
    return ok({"modules": tenancy.MODULES, "admin_permissions": tenancy.ADMIN_PERMISSIONS, "plans": tenancy.PLANS, "evidence_formats": formats})


@router.get("/companies")
def companies(user=Depends(super_admin), db=Depends(get_db, scope="function")):
    return ok([summary(db, c) for c in db.scalars(select(Organization).order_by(Organization.name))])


@router.get("/companies/{key}")
def company_detail(key: str, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    return ok(summary(db, company(db, key)))


FIELDS = ["name", "plan", "subscription_start", "subscription_end", "renewal_status", "grace_days",
          "user_limit", "storage_quota_mb", "modules", "admin_permissions", "white_label", "evidence_formats", "branding_approval", "backup_settings"]


def apply(row, data, fields_set):
    for field in FIELDS:
        if field in fields_set:
            value = getattr(data, field)
            if field in ("modules", "admin_permissions") and value is not None:
                catalog = tenancy.MODULES if field == "modules" else tenancy.ADMIN_PERMISSIONS
                current = (tenancy.enabled_modules if field == "modules" else tenancy.admin_controls)(row) if row.id else {k: k not in tenancy.OFF_BY_DEFAULT for k in catalog}
                value = {**current, **value}
            if field == "backup_settings" and value is not None:
                value = value.model_dump()
            setattr(row, field, value)


@router.post("/companies", status_code=201)
def create_company(data: CompanyInput, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    if db.scalar(select(Organization.id).where(func.lower(Organization.code) == data.code.lower())):
        raise HTTPException(409, "A company with this code already exists")
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    try:
        ZoneInfo(data.timezone)
    except ZoneInfoNotFoundError:
        raise HTTPException(422, "Use an IANA timezone such as Asia/Kolkata")
    row = Organization(code=data.code.upper(), name=data.name.strip(), timezone=data.timezone, status="Active",
                       is_active=True, plan=data.plan or "Basic", renewal_status=data.renewal_status or "Manual",
                       grace_days=data.grace_days or 0, created_by=user.id, updated_by=user.id)
    apply(row, data, data.model_fields_set - {"plan", "renewal_status", "grace_days"})
    db.add(row)
    db.flush()
    # Units of measure, project statuses and categories every company needs.
    from app.services.performance_seed import initialize
    initialize(db)
    audit(db, request, user, row, "platform.company_created", new=summary(db, row))
    db.flush()
    return ok(summary(db, row))


@router.put("/companies/{key}")
def update_company(key: str, data: Settings, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    row = company(db, key)
    if row.version != data.version:
        raise HTTPException(409, "This company changed. Refresh before editing")
    before = summary(db, row)
    apply(row, data, data.model_fields_set - {"version"})
    row.updated_by = user.id
    db.flush()
    after = summary(db, row)
    changed = {k: {"from": before[k], "to": after[k]} for k in after if before.get(k) != after[k] and k not in ("version",)}
    audit(db, request, user, row, "platform.company_updated", old=before, new={"changes": changed})
    if row.user_limit is not None and tenancy.active_employees(db, row.id) >= row.user_limit:
        tenancy.notify(db, row.id, "company_admin", "user_limit_reached", "User limit reached",
                       f"{row.name} is using {tenancy.active_employees(db, row.id)} of {row.user_limit} allowed active users.")
    db.flush()
    return ok(summary(db, row))


TRANSITIONS = {
    "suspend": ({"Active"}, "Suspended"),
    "archive": ({"Active", "Suspended"}, "Archived"),
    "reactivate": ({"Suspended"}, "Active"),
    "activate": ({"Archived"}, "Active"),
}


@router.post("/companies/{key}/status")
def change_status(key: str, data: StatusInput, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    row = company(db, key)
    allowed, target = TRANSITIONS[data.action]
    if row.status not in allowed:
        raise HTTPException(409, f"A {row.status.lower()} company cannot be {data.action}d")
    old = row.status  # the Super Admin is never restricted; the company's users are signed out
    row.status, row.is_active, row.updated_by = target, target == "Active", user.id
    if target != "Active":
        from app.services.auth import revoke_all
        for account in db.scalars(select(User).where(User.organization_id == row.id, User.is_super_admin.is_(False))):
            revoke_all(db, account)
    db.flush()
    audit(db, request, user, row, f"platform.company_{data.action}d", old={"status": old}, new={"status": target, "reason": data.reason})
    tenancy.notify(db, row.id, "company_admin", "company_status", f"Company {target.lower()}",
                   f"The platform administrator set {row.name} to {target}. Reason: {data.reason}", once_per_day=False)
    return ok(summary(db, row))


@router.get("/notifications")
def platform_notifications(user=Depends(super_admin), db=Depends(get_db, scope="function")):
    rows = db.scalars(select(Notification).where(Notification.audience == "platform").order_by(Notification.created_at.desc()).limit(200))
    return ok([{"id": n.id, "kind": n.kind, "title": n.title, "message": n.message, "created_at": n.created_at, "read_at": n.read_at} for n in rows])


company_router = APIRouter(prefix="/notifications", tags=["Notifications"])


@company_router.get("")
def company_notifications(user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Notices for this company's administrators (e.g. user limit reached, status changes)."""
    if not (user.is_super_admin or tenancy.is_company_admin(user)):
        return ok([])
    rows = db.scalars(select(Notification).where(Notification.audience == "company_admin", Notification.organization_id == user.organization_id,
                                                 ~Notification.kind.startswith("upload_"))  # upload notices (2026-11-21) are no longer shown
                      .order_by(Notification.created_at.desc()).limit(100))
    # Old aggregate KPA notices may mention projects that no longer require a manager.
    # Keep stored notifications intact and show one message based on current assignments.
    from app.services import project_kpa
    current_message = None
    checked_kpa = False
    notices = []
    for n in rows:
        message = n.message
        if n.kind == "project_kpa_exceptions":
            if checked_kpa:
                continue
            checked_kpa = True
            current_message = project_kpa.exception_message(project_kpa.state(db, user.organization_id))
            if not current_message:
                continue
            message = current_message
        notices.append({"id": n.id, "kind": n.kind, "title": n.title, "message": message, "created_at": n.created_at, "read_at": n.read_at})
    return ok(notices)


# ---- Company Admin accounts (managed only by the platform Super Admin) ----

class AdminInput(Input):
    full_name: str = Field(min_length=2, max_length=160)
    login: str = Field(min_length=3, max_length=254, pattern=r"^[A-Za-z0-9._@+-]+$")
    password: str = Field(min_length=12, max_length=256)


class AdminStatusInput(Input):
    active: bool
    reason: str = Field(min_length=3, max_length=2000)


class AdminPasswordInput(Input):
    password: str = Field(min_length=12, max_length=256)


def admin_role(db):
    from app.models import Role
    role = db.scalar(select(Role).where(Role.name == "System Administrator", Role.organization_id.is_(None)))
    if not role:
        raise HTTPException(500, "The built-in System Administrator role is missing")
    return role


def company_admins(db, company_id):
    """Accounts of this company holding an organisation-wide administration grant."""
    from app.models import UserRole
    rows = db.scalars(select(User).where(User.organization_id == company_id, User.is_super_admin.is_(False)))
    result = []
    for account in rows:
        grants = [g for g in account.grants if g.scope == "organization" and any(p.permission.code == "admin.users" for p in g.role.permissions)]
        if grants:
            result.append({"id": account.id, "full_name": account.full_name, "login": account.email,
                           "employee_id": account.employee_id, "active": account.is_active,
                           "must_change_password": account.must_change_password, "roles": [g.role.name for g in grants]})
    return result


def admin_account(db, company_id, key):
    account = db.get(User, key)
    if not account or account.organization_id != company_id or account.is_super_admin:
        raise HTTPException(404, "Company Admin not found")
    return account


@router.get("/companies/{key}/admins")
def list_admins(key: str, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    return ok(company_admins(db, company(db, key).id))


@router.post("/companies/{key}/admins", status_code=201)
def create_admin(key: str, data: AdminInput, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.core.security import hash_password
    from app.models import UserRole
    row = company(db, key)
    login = data.login.strip().lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == login)):
        raise HTTPException(409, "This login is already used by another account")
    account = User(email=login, full_name=data.full_name.strip(), password_hash=hash_password(data.password),
                   organization_id=row.id, must_change_password=True, created_by=user.id, updated_by=user.id)
    db.add(account)
    db.flush()
    db.add(UserRole(user_id=account.id, role_id=admin_role(db).id, scope="organization"))
    db.flush()
    audit(db, request, user, row, "platform.company_admin_created", new={"user_id": account.id, "login": login, "full_name": account.full_name})
    return ok({"id": account.id, "login": login})


@router.put("/companies/{key}/admins/{account_id}/status")
def admin_status(key: str, account_id: str, data: AdminStatusInput, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.services.auth import revoke_all
    row = company(db, key)
    account = admin_account(db, row.id, account_id)
    old = account.is_active
    account.is_active, account.updated_by = data.active, user.id
    if not data.active:
        revoke_all(db, account)
    db.flush()
    audit(db, request, user, row, "platform.company_admin_" + ("activated" if data.active else "suspended"),
          old={"active": old}, new={"user_id": account.id, "active": data.active, "reason": data.reason})
    return ok({"id": account.id, "active": account.is_active})


@router.post("/companies/{key}/admins/{account_id}/reset-password")
def admin_reset_password(key: str, account_id: str, data: AdminPasswordInput, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.core.security import hash_password
    from app.services.auth import revoke_all
    row = company(db, key)
    account = admin_account(db, row.id, account_id)
    account.password_hash = hash_password(data.password)
    account.must_change_password = True  # the admin sets their own at next sign-in
    revoke_all(db, account)
    db.flush()
    audit(db, request, user, row, "platform.company_admin_password_reset", new={"user_id": account.id})  # never the password
    return ok({"id": account.id, "must_change_password": True})


@router.delete("/companies/{key}/admins/{account_id}")
def remove_admin(key: str, account_id: str, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Remove Company Admin access: organisation-wide administration grants are removed.
    An admin-only login (not linked to an employee) is also deactivated; an employee keeps
    their own employee access."""
    from app.models import UserRole
    from app.services.auth import revoke_all
    row = company(db, key)
    account = admin_account(db, row.id, account_id)
    removed = []
    for grant in list(account.grants):
        if grant.scope == "organization" and any(p.permission.code == "admin.users" for p in grant.role.permissions):
            removed.append(grant.role.name)
            db.delete(grant)
    if not removed:
        raise HTTPException(404, "This account has no Company Admin access")
    if not account.employee_id:
        account.is_active = False
    revoke_all(db, account)
    db.flush()
    audit(db, request, user, row, "platform.company_admin_removed", old={"roles": removed}, new={"user_id": account.id, "login_deactivated": not account.employee_id})
    return ok({"id": account.id, "removed": removed})


# ---- Storage (Super Admin: every company; Company Admin: own company) ----

class StorageInput(Input):
    storage_quota_mb: int | None = Field(default=None, ge=0, le=100_000_000)
    blocked: bool = False
    alert_levels: list[int] = Field(default_factory=lambda: [80, 90, 100], min_length=1, max_length=5)
    reason: str = Field(min_length=3, max_length=2000)
    version: int = Field(ge=1)


class AlertLevelsInput(Input):
    alert_levels: list[int] = Field(min_length=1, max_length=5)


@router.get("/storage")
def platform_storage(user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.services import storage
    return ok([storage.summary(db, c) for c in db.scalars(select(Organization).order_by(Organization.name))])


@router.get("/companies/{key}/storage")
def company_storage_detail(key: str, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.services import storage
    return ok(storage.dashboard(db, company(db, key)))


@router.put("/companies/{key}/storage")
def set_company_storage(key: str, data: StorageInput, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Increase, decrease or block storage. Existing evidence is never removed."""
    from app.services import storage
    row = company(db, key)
    if row.version != data.version:
        raise HTTPException(409, "This company changed. Refresh before editing")
    before = storage.summary(db, row)
    row.storage_quota_mb, row.storage_blocked = data.storage_quota_mb, data.blocked
    row.storage_alert_levels = storage.set_levels(data.alert_levels)
    row.updated_by = user.id
    db.flush()
    after = storage.summary(db, row)
    audit(db, request, user, row, "platform.storage_changed",
          old={k: before[k] for k in ("storage_quota_mb", "blocked", "alert_levels")},
          new={**{k: after[k] for k in ("storage_quota_mb", "blocked", "alert_levels")}, "reason": data.reason})
    storage.alert(db, row)
    if data.blocked and not before["blocked"]:
        tenancy.notify(db, row.id, "company_admin", "storage_blocked", "Evidence uploads blocked",
                       f"The platform administrator blocked new evidence uploads for {row.name}. Existing evidence remains viewable. Reason: {data.reason}", once_per_day=False)
    db.flush()
    return ok(storage.summary(db, row))


storage_router = APIRouter(prefix="/storage", tags=["Storage"])


def company_admin(user=Depends(current_user)):
    from app.services.performance import is_admin
    if not (user.is_super_admin or is_admin(user)):
        raise HTTPException(403, "Company Admin access is required")
    return user


@storage_router.get("")
def my_storage(user=Depends(company_admin), db=Depends(get_db, scope="function")):
    """This company's storage only."""
    from app.services import storage
    return ok(storage.dashboard(db, db.get(Organization, user.organization_id)))


@storage_router.put("/alerts")
def my_storage_alerts(data: AlertLevelsInput, request: Request, user=Depends(company_admin), db=Depends(get_db, scope="function")):
    from app.services import storage
    from app.services.audit import record
    row = db.get(Organization, user.organization_id)
    old = storage.levels(row)
    levels = storage.set_levels(data.alert_levels)
    from sqlalchemy import update
    db.execute(update(Organization).where(Organization.id == row.id).values(storage_alert_levels=levels).execution_options(synchronize_session=False))
    record(db, request, user, "storage.alert_levels_changed", row, old={"alert_levels": old}, new={"alert_levels": levels})
    return ok({"alert_levels": levels})


# ---- Audit log: platform view and tamper check ----

def archive_filter(db, organization_id=None):
    """Hide entries archived by the Super Admin (before each company's audit_archived_before)."""
    from sqlalchemy import and_, or_
    query = select(Organization.id, Organization.audit_archived_before).where(Organization.audit_archived_before.is_not(None))
    if organization_id:
        query = query.where(Organization.id == organization_id)
    hidden = [and_(AuditLog.organization_id == org, AuditLog.created_at < cutoff) for org, cutoff in db.execute(query)]
    return ~or_(*hidden) if hidden else None


@router.get("/audit")
def platform_audit(company_id: str | None = None, action: str | None = Query(None, max_length=100),
                   include_archived: bool = False,
                   page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                   user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Audit entries of every company (or one), newest first, with actor names.
    Archived entries are left out unless include_archived is set."""
    from app.models import AuditLog
    filters = []
    if company_id:
        filters.append(AuditLog.organization_id == company_id)
    if action:
        filters.append(AuditLog.action.ilike(f"%{action.strip()}%"))
    if not include_archived:
        hide = archive_filter(db, company_id)
        if hide is not None:
            filters.append(hide)
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*filters)) or 0
    rows = db.scalars(select(AuditLog).where(*filters).order_by(AuditLog.created_at.desc(), AuditLog.id)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows if r.user_id})))}
    companies = {o.id: o.name for o in db.scalars(select(Organization))}
    return ok({"total": total, "items": [{
        "id": r.id, "created_at": r.created_at, "company": companies.get(r.organization_id), "actor": names.get(r.user_id, "—"),
        "action": r.action, "entity_type": r.entity_type, "entity_id": r.entity_id, "ip_address": r.ip_address,
        "support_session_id": r.support_session_id, "sealed": r.chain_seq is not None, "new_value": r.new_value, "old_value": r.old_value,
    } for r in rows]})


@router.post("/audit/verify")
def platform_audit_verify(company_id: str | None = None, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Seal pending entries, then recompute each company's chain."""
    from app.services.audit_chain import seal, verify
    seal(db, company_id)
    db.flush()
    targets = [company(db, company_id)] if company_id else list(db.scalars(select(Organization).order_by(Organization.name)))
    return ok([{"company_id": c.id, "company": c.name, **verify(db, c.id)} for c in targets])


# Audit archive: the Super Admin downloads a company's entries older than a date, then
# hides them from the audit screens. Entries are never deleted (the database account
# cannot delete them and the sealed chain must stay verifiable).

def _cutoff(row, before: date):
    from datetime import datetime, time
    from zoneinfo import ZoneInfo
    try:
        zone = ZoneInfo(row.timezone or "Asia/Kolkata")
    except Exception:
        zone = ZoneInfo("Asia/Kolkata")
    if before > datetime.now(zone).date():
        raise HTTPException(422, "The archive date cannot be in the future")
    return datetime.combine(before, time.min, zone)


@router.get("/audit/archives")
def audit_archives(user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Each company's archive date and how many entries it hides."""
    out = []
    for c in db.scalars(select(Organization).order_by(Organization.name)):
        hidden = 0
        if c.audit_archived_before:
            hidden = db.scalar(select(func.count()).select_from(AuditLog).where(
                AuditLog.organization_id == c.id, AuditLog.created_at < c.audit_archived_before)) or 0
        out.append({"company_id": c.id, "company": c.name, "archived_before": c.audit_archived_before, "hidden": hidden})
    return ok(out)


@router.get("/audit/archive/download")
def audit_archive_download(request: Request, company_id: str, before: date,
                           user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Excel of a company's audit entries before the date (start of that day, company time)."""
    from app.services.data_admin import audit_workbook
    row = company(db, company_id)
    cutoff = _cutoff(row, before)
    content, count = audit_workbook(db, request, user, organization_id=row.id, before=cutoff, log=False)
    audit(db, request, user, row, "audit.archive_downloaded", new={"before": before.isoformat(), "rows": count})
    name = f"audit-archive-{row.code}-before-{before:%Y-%m-%d}.xlsx"
    return Response(content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


class ArchiveInput(Input):
    company_id: str
    before: date | None = None  # None restores (shows) every archived entry


@router.post("/audit/archive", dependencies=[Depends(trusted_origin)])
def audit_archive(data: ArchiveInput, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Hide entries before the date from the audit screens (or show them again)."""
    from sqlalchemy import update
    row = company(db, data.company_id)
    cutoff = _cutoff(row, data.before) if data.before else None
    old = row.audit_archived_before
    hidden = 0
    if cutoff:
        hidden = db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.organization_id == row.id, AuditLog.created_at < cutoff)) or 0
    db.execute(update(Organization).where(Organization.id == row.id).values(audit_archived_before=cutoff)
               .execution_options(synchronize_session=False))
    audit(db, request, user, row, "audit.archived" if cutoff else "audit.archive_restored",
          old={"archived_before": old.isoformat() if old else None},
          new={"archived_before": cutoff.isoformat() if cutoff else None, "hidden": hidden})
    return ok({"archived_before": cutoff, "hidden": hidden})


# ---- Support access (Super Admin) and its approval (Company Admin) ----

class SupportRequestInput(Input):
    company_id: str
    target_user_id: str
    reason: str = Field(min_length=10, max_length=2000)
    consent_method: Literal["company_admin", "attested"]
    consent_reference: str | None = Field(default=None, max_length=300)
    confirm: bool = False  # "I confirm consent was given", required for attested consent


@router.get("/companies/{key}/users")
def company_users(key: str, search: str = Query("", max_length=100), user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Users of a company a support session may act as (not Super Admins)."""
    row = company(db, key)
    query = select(User).where(User.organization_id == row.id, User.is_active.is_(True), User.is_super_admin.is_(False))
    if search.strip():
        term = f"%{search.strip()}%"
        query = query.where((User.full_name.ilike(term)) | (User.email.ilike(term)))
    from app.models import Employee
    result = []
    for u in db.scalars(query.order_by(User.full_name).limit(50)):
        emp = db.get(Employee, u.employee_id) if u.employee_id else None
        result.append({"id": u.id, "name": u.full_name, "login": u.email or (emp.employee_number if emp else ""),
                        "roles": [g.role.name for g in u.grants]})
    return ok(result)


@router.get("/support-sessions")
def support_sessions(user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.models import SupportSession
    from app.services import support
    rows = db.scalars(select(SupportSession).order_by(SupportSession.requested_at.desc()).limit(200)).all()
    data = [support.view(db, s) for s in rows]
    db.flush()
    return ok(data)


@router.post("/support-sessions", status_code=201)
def request_support(data: SupportRequestInput, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.services import support
    if data.consent_method == "attested" and not data.confirm:
        raise HTTPException(422, "Confirm that the company gave consent before recording it")
    s = support.create(db, request, user, data.company_id, data.target_user_id, data.reason, data.consent_method, data.consent_reference)
    return ok(support.view(db, s))


@router.post("/support-sessions/{key}/start", dependencies=[Depends(trusted_origin)])
def start_support(key: str, request: Request, response: Response, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    """Begin the approved support session: this browser now acts as the user (60 minutes at most)."""
    from app.services import support
    from app.api.v1.auth import cookie
    result, raw = support.start(db, request, user, key)
    cookie(response, raw)
    return ok(result)


@router.post("/support-sessions/{key}/cancel")
def cancel_support(key: str, request: Request, user=Depends(super_admin), db=Depends(get_db, scope="function")):
    from app.models import SupportSession
    from app.services.audit import add
    s = db.get(SupportSession, key)
    if not s or s.super_admin_id != user.id or s.status not in ("Requested", "Approved"):
        raise HTTPException(404, "Open support request not found")
    s.status = "Cancelled"
    add(db, request, s.organization_id, user.id, "support.access_cancelled", "SupportSession", s.id)
    return ok({"id": s.id, "status": s.status})


support_router = APIRouter(prefix="/support-requests", tags=["Support access"])


def company_admin_only(user=Depends(current_user)):
    from app.core.permissions import scopes as _scopes
    if user.is_super_admin or "organization" not in _scopes(user, "admin.users"):
        raise HTTPException(403, "Only the Company Admin can decide on support access")
    return user


class SupportDecisionInput(Input):
    approve: bool
    remarks: str = Field(default="", max_length=2000)


@support_router.get("")
def my_support_requests(user=Depends(company_admin_only), db=Depends(get_db, scope="function")):
    """Support access requests for this company, newest first."""
    from app.models import SupportSession
    from app.services import support
    rows = db.scalars(select(SupportSession).where(SupportSession.organization_id == user.organization_id)
                      .order_by(SupportSession.requested_at.desc()).limit(100)).all()
    data = [support.view(db, s) for s in rows]
    db.flush()
    return ok(data)


@support_router.post("/{key}/decision")
def decide_support_request(key: str, data: SupportDecisionInput, request: Request, user=Depends(company_admin_only), db=Depends(get_db, scope="function")):
    from app.services import support
    return ok(support.view(db, support.decide(db, request, user, key, data.approve, data.remarks)))
