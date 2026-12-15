"""Company (tenant) controls set by the platform Super Admin.

* Status and subscription: a suspended, archived or expired company cannot sign in.
* Module switches: a disabled module is hidden in the menus and refused by the API.
* Company Admin controls: a control the Super Admin switched off is hidden and refused
  for that company's administrators (users holding an organisation-wide grant).
* User limit: no new (or re-activated) employee beyond the company's limit.

NULL settings mean "everything enabled / unlimited", so the existing company keeps
working exactly as before until the Super Admin changes something.
The platform Super Admin is never restricted by these rules.
"""
import re
from datetime import date, timedelta, datetime, timezone
from fastapi import HTTPException
from sqlalchemy import select, func
from app.models import Organization, Employee, Notification

MODULES = {
    "kpa": "KPA Management",
    "appraisal": "Employee Appraisal",
    "pms": "Performance Management System (PMS)",
    "dashboards": "Dashboards",
    "evidence": "Evidence Management",
    "reports": "Reports and Analytics",
    "org_chart": "Organisation Chart",
    "directory": "Employee Directory",
    "notifications": "Notifications",
    "admin_settings": "Admin Settings",
    # Further suite modules shown as buttons on the company's home (module launcher).
    "project_monitoring": "Project Monitoring",
    "project_mm": "Project MM (Materials Management)",
    "project_finance": "Project Finance",
    "project_ppm": "Project PPM",
    "project_safety": "Safety",
}
ADMIN_PERMISSIONS = {
    "onboarding": "Employee onboarding and deactivation",
    "roles": "Role management",
    "kpa_setup": "KPA creation and allocation",
    "targets": "Target setting",
    "evidence_formats": "Evidence format control",
    "storage": "Storage monitoring",
    "org_chart_manage": "Organisation chart management",
    "reports": "Report access",
    "branding": "Branding configuration",
    "backup_generate": "Generate evidence backups",
    "backup_download": "Download evidence backups",
    "backup_personal": "Include employee personal details in backups",
    "backup_deleted": "Include deleted / archived evidence in backups",
    "backup_videos": "Include videos in backups",
}
# Controls that start switched off until the Super Admin allows them.
OFF_BY_DEFAULT = {"backup_deleted"}
PLANS = ("Basic", "Standard", "Premium")
WRITES = {"POST", "PUT", "PATCH", "DELETE"}

# (key, methods or None for all, path pattern under /api/v1)
MODULE_RULES = [
    ("dashboards", None, r"^/performance/(workflow/)?(admin/dashboard|department-head/dashboard|dashboard)$"),
    ("appraisal", None, r"^/performance/workflow/(reviews|review-summary)"),
    ("reports", None, r"^/performance/workflow/(reports/export|project-reports/export|annual-matrix/export)|^/performance/export/"),
    ("evidence", None, r"^/backups|^/storage|^/performance/workflow/(evidence|evidence-admin)(/|$)|^/performance/workflow/monthly/[^/]+/evidence|^/performance/(evidence|monthly/[^/]+/evidence|actuals/evidenced)"),
    ("org_chart", None, r"^/performance/structures"),
    # Other modules look employees up, so only the Employee List's own actions are refused.
    ("directory", None, r"^/employee-import|^/employees/facets$"),
    ("directory", WRITES, r"^/employees(/|$)"),
    ("pms", None, r"^/performance/(project-contracts|projects|project-assignments|project-masters)|^/performance/workflow/(projects|project-assignments|project-mappings|project-actuals)"),
    ("kpa", None, r"^/performance/library|^/performance/(plans|monthly|targets|actuals|role-assignments|directory)|^/performance/workflow/(monthly|my-plans|my-monthly|assigned-plans|weightages|workbook|kpa/|team)"),
    ("admin_settings", None, r"^/performance/workflow/(policy|inauguration(?:/voice)?)$|^/audit-logs"),
    ("notifications", None, r"^/notifications"),
    ("project_monitoring", None, r"^/monitoring(/|$)"),
    ("project_mm", None, r"^/mm(/|$)"),
    ("project_ppm", None, r"^/ppm(/|$)"),
    ("project_safety", None, r"^/safety(/|$)"),
]
ADMIN_RULES = [
    # Adding and removing employees (editing details stays with the Employee Directory).
    ("onboarding", {"POST", "DELETE"}, r"^/employees(/|$)"),
    ("onboarding", WRITES, r"^/employee-import|^/accounts$"),
    ("roles", WRITES, r"^/performance/workflow/security/roles|^/performance/workflow/security/accounts/[^/]+/(grant|roles/)"),
    ("kpa_setup", WRITES, r"^/performance/library|^/performance/workflow/(kpa/|project-mappings)"),
    ("targets", WRITES, r"^/performance/targets|^/performance/workflow/(workbook|weightages)"),
    ("evidence_formats", WRITES, r"^/performance/workflow/policy$"),
    ("storage", None, r"^/performance/workflow/evidence-admin|^/storage"),
    ("backup_generate", {"POST"}, r"^/backups$"),
    ("backup_download", None, r"^/backups/[^/]+/link$"),
    ("org_chart_manage", WRITES, r"^/performance/structures"),
    ("reports", None, r"^/performance/workflow/(reports/export|project-reports/export|annual-matrix/export)|^/performance/export/|^/audit-logs/export"),
    ("branding", WRITES, r"^/branding"),
]
_compiled = lambda rules: [(k, m, re.compile(p)) for k, m, p in rules]
MODULE_RULES, ADMIN_RULES = _compiled(MODULE_RULES), _compiled(ADMIN_RULES)


def enabled_modules(org):
    saved = org.modules or {}
    return {key: bool(saved.get(key, True)) for key in MODULES}


def admin_controls(org):
    saved = org.admin_permissions or {}
    return {key: bool(saved.get(key, key not in OFF_BY_DEFAULT)) for key in ADMIN_PERMISSIONS}


def is_company_admin(user):
    return any(g.scope == "organization" for g in user.grants)


def subscription_state(org, today=None):
    """'active', 'grace' (expired but within the grace period) or 'expired'."""
    today = today or date.today()
    if not org.subscription_end or today <= org.subscription_end:
        return "active", None
    grace_end = org.subscription_end + timedelta(days=org.grace_days or 0)
    return ("grace", grace_end) if today <= grace_end else ("expired", grace_end)


def company_block_reason(org):
    """Why the company's users may not sign in, or None."""
    if not org or org.status == "Suspended":
        return "Your company account is suspended. Contact the platform administrator."
    if org.status == "Archived" or not org.is_active:
        return "Your company account is no longer active. Contact the platform administrator."
    if subscription_state(org)[0] == "expired":
        return "Your company's subscription has expired. Contact the platform administrator to renew it."
    return None


def check_request(db, user, method, path):
    """Refuse API calls to disabled modules or Company Admin controls (path under /api/v1)."""
    if getattr(user, "is_super_admin", False):
        return
    org = db.get(Organization, user.organization_id)
    reason = company_block_reason(org)
    if reason:
        raise HTTPException(403, reason)
    modules = enabled_modules(org)
    for key, methods, pattern in MODULE_RULES:
        if not modules[key] and (methods is None or method in methods) and pattern.search(path):
            raise HTTPException(403, f"The {MODULES[key]} module is not enabled for your company.")
    if is_company_admin(user):
        controls = admin_controls(org)
        for key, methods, pattern in ADMIN_RULES:
            if not controls[key] and (methods is None or method in methods) and pattern.search(path):
                raise HTTPException(403, f"{ADMIN_PERMISSIONS[key]} is not available to your company's administrators.")


def active_employees(db, organization_id):
    return db.scalar(select(func.count()).select_from(Employee).where(
        Employee.organization_id == organization_id, Employee.deleted_at.is_(None),
        Employee.status.in_(("Active", "Transferred")))) or 0


def notify(db, organization_id, audience, kind, title, message, once_per_day=True):
    """Add an in-app notification (deduplicated per company, audience and kind per day)."""
    if once_per_day:
        since = datetime.now(timezone.utc) - timedelta(days=1)
        if db.scalar(select(Notification.id).where(
                Notification.organization_id.is_(organization_id) if organization_id is None else Notification.organization_id == organization_id,
                Notification.audience == audience, Notification.kind == kind, Notification.created_at >= since)):
            return
    db.add(Notification(organization_id=organization_id, audience=audience, kind=kind, title=title, message=message))


class UserLimitReached(HTTPException):
    def __init__(self, organization_id, current, limit):
        super().__init__(409, f"User limit reached: {current} of {limit} active users. Ask the platform administrator to raise the limit.")
        self.organization_id = organization_id


def ensure_user_capacity(db, organization_id, adding=1):
    """Refuse a new active employee when the company's user limit is reached."""
    org = db.get(Organization, organization_id)
    if not org or org.user_limit is None:
        return
    current = active_employees(db, organization_id)
    if current + adding > org.user_limit:
        raise UserLimitReached(organization_id, current, org.user_limit)


def record_limit_notice(db, organization_id):
    """Tell the Company Admin and the Super Admin that the user limit stopped an addition.
    Called after the refused change was rolled back, then committed on its own."""
    org = db.get(Organization, organization_id)
    message = (f"{org.name} has reached its limit of {org.user_limit} active users "
               f"({active_employees(db, organization_id)} in use). New employees cannot be added until the limit is raised.")
    for audience, target in (("company_admin", organization_id), ("platform", None)):
        notify(db, target, audience, "user_limit_reached", "User limit reached", message)
    db.commit()


def company_summary(db, org):
    state, grace_end = subscription_state(org)
    return {
        "id": org.id, "code": org.code, "name": org.name, "status": org.status, "plan": org.plan,
        "subscription_start": org.subscription_start, "subscription_end": org.subscription_end,
        "renewal_status": org.renewal_status, "grace_days": org.grace_days,
        "subscription_state": state, "grace_ends": grace_end,
        "user_limit": org.user_limit, "active_users": active_employees(db, org.id),
        "storage_quota_mb": org.storage_quota_mb, "white_label": org.white_label,
        "modules": enabled_modules(org), "admin_permissions": admin_controls(org),
    }
