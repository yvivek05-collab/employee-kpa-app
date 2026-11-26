"""Company storage: quota, upload blocking, usage alerts and the usage dashboard.

Usage is the bytes actually stored for evidence files (an administrator's permanent file
delete frees its space; the evidence entry itself is kept). When a company is at its quota,
or the Super Admin blocked uploads, new evidence is refused while existing evidence stays
viewable and downloadable.
"""
from fastapi import HTTPException
from sqlalchemy import select, func, update
from app.models import Organization, PerformanceEvidence, Employee, OrganizationNode
from app.services.tenancy import notify

DEFAULT_LEVELS = [80, 90, 100]
MB = 1024 * 1024
LARGE_FILE = 5 * MB


def levels(org):
    return sorted({int(x) for x in (org.storage_alert_levels or DEFAULT_LEVELS)})


def stored():
    return PerformanceEvidence.stored_bytes  # bytes kept on disk or (older files) in the database


def usage(db, organization_id):
    used, files, last = db.execute(
        select(func.coalesce(func.sum(stored()), 0), func.count().filter(stored() > 0), func.max(PerformanceEvidence.created_at))
        .where(PerformanceEvidence.organization_id == organization_id)).one()
    return int(used or 0), int(files or 0), last


def summary(db, org):
    used, files, last = usage(db, org.id)
    quota = org.storage_quota_mb * MB if org.storage_quota_mb is not None else None
    return {
        "company_id": org.id, "company": org.name, "code": org.code, "status": org.status,
        "allocated_bytes": quota, "used_bytes": used,
        "available_bytes": None if quota is None else max(0, quota - used),
        "percent": None if not quota else round(used * 100 / quota, 1) if quota else None,
        "files": files, "last_upload": last, "blocked": org.storage_blocked,
        "alert_levels": levels(org), "storage_quota_mb": org.storage_quota_mb, "version": org.version,
    }


def _human(n):
    return f"{n / MB:.1f} MB" if n < 1024 * MB else f"{n / 1024 / MB:.2f} GB"


def check_upload(db, organization_id, size):
    """Refuse a new evidence file when uploads are blocked or the quota would be exceeded."""
    org = db.get(Organization, organization_id)
    if org.storage_blocked:
        raise HTTPException(409, "New evidence uploads are blocked for your company by the platform administrator. Existing evidence remains viewable and downloadable.")
    if org.storage_quota_mb is None:
        return
    used = usage(db, organization_id)[0]
    quota = org.storage_quota_mb * MB
    if used + size > quota:
        raise StorageFull(organization_id, f"Your company's storage is full ({_human(used)} of {_human(quota)} used). New evidence cannot be uploaded; existing evidence remains viewable and downloadable. Contact your administrator.")


class StorageFull(HTTPException):
    def __init__(self, organization_id, message):
        super().__init__(409, message)
        self.organization_id = organization_id


def record_full(db, organization_id):
    """After a refused upload was rolled back: send the 100 % alert (once) and keep it."""
    alert(db, db.get(Organization, organization_id), force_level=100)
    db.commit()


def alert(db, org, used=None, force_level=None):
    """Notify the Company Admin and the Super Admin once each time usage crosses a level."""
    if org.storage_quota_mb in (None, 0):
        return
    used = usage(db, org.id)[0] if used is None else used
    percent = used * 100 / (org.storage_quota_mb * MB)
    reached = [lvl for lvl in levels(org) if percent >= lvl]
    if force_level:
        reached.append(force_level)
    level = max(reached, default=0)
    # Plain UPDATE: does not bump the company's edit version, so uploads never collide
    # with each other or with the Super Admin editing the company.
    set_level = lambda value: db.execute(update(Organization).where(Organization.id == org.id).values(storage_alert_level=value).execution_options(synchronize_session=False))
    previous = db.scalar(select(Organization.storage_alert_level).where(Organization.id == org.id)) or 0
    if level <= previous:
        if level < previous:
            set_level(level)  # usage fell (files deleted or quota raised)
        return
    set_level(level)
    message = (f"{org.name} has used {percent:.0f}% of its storage ({_human(used)} of {_human(org.storage_quota_mb * MB)})."
               + (" New evidence uploads are now refused; existing evidence stays available." if level >= 100 else ""))
    for audience, target in (("company_admin", org.id), ("platform", None)):
        notify(db, target, audience, f"storage_{level}", f"Storage {level}% reached", message, once_per_day=False)


def dashboard(db, org):
    """Full storage dashboard for one company."""
    rows = db.execute(
        select(PerformanceEvidence.id, PerformanceEvidence.file_name, PerformanceEvidence.media_type, PerformanceEvidence.created_at,
               PerformanceEvidence.previous_id, stored().label("bytes"), Employee.id, Employee.employee_number, Employee.full_name,
               OrganizationNode.name)
        .join(Employee, Employee.id == PerformanceEvidence.employee_id)
        .outerjoin(OrganizationNode, OrganizationNode.id == Employee.department_id)
        .where(PerformanceEvidence.organization_id == org.id, stored() > 0)).all()
    replaced = set(db.scalars(select(PerformanceEvidence.previous_id).where(
        PerformanceEvidence.organization_id == org.id, PerformanceEvidence.previous_id.is_not(None))))

    def group(key):
        totals = {}
        for r in rows:
            k = key(r)
            item = totals.setdefault(k, {"name": k, "bytes": 0, "files": 0})
            item["bytes"] += r.bytes
            item["files"] += 1
        return sorted(totals.values(), key=lambda x: -x["bytes"])

    extension = lambda r: (r.file_name.rsplit(".", 1)[-1].upper() if "." in r.file_name else "Other")
    large = sorted((r for r in rows if r.bytes >= LARGE_FILE), key=lambda r: -r.bytes)[:20]
    old_versions = [r for r in rows if r.id in replaced]
    total = sum(r.bytes for r in rows)
    recommendations = []
    if large:
        recommendations.append(f"{len(large)} file(s) over {LARGE_FILE // MB} MB use {_human(sum(r.bytes for r in large))}. Ask employees to upload compressed PDFs or smaller images.")
    if old_versions:
        recommendations.append(f"{len(old_versions)} older version(s) of replaced evidence use {_human(sum(r.bytes for r in old_versions))}. After the appraisal year is closed, they can be removed in Evidence Files.")
    data = summary(db, org)
    data.update({
        "by_module": [
            {"name": "KPA evidence", "bytes": total, "files": len(rows)},
            {"name": "Appraisal evidence", "bytes": 0, "files": 0},
            {"name": "PMS documents", "bytes": 0, "files": 0},
            {"name": "Organisation documents", "bytes": 0, "files": 0},
            {"name": "Reports / exports", "bytes": 0, "files": 0, "note": "Generated on download; not stored"},
        ],
        "by_employee": group(lambda r: f"{r.full_name or r.employee_number} ({r.employee_number})")[:50],
        "by_department": group(lambda r: r.name or "Not assigned"),
        "by_file_type": group(extension),
        "large_files": [{"id": r.id, "file_name": r.file_name, "bytes": r.bytes, "employee": f"{r.full_name or r.employee_number} ({r.employee_number})",
                         "uploaded": r.created_at, "older_version": r.id in replaced} for r in large],
        "recommendations": recommendations or ["No clean-up needed."],
    })
    return data


def set_levels(values):
    cleaned = sorted({int(v) for v in values})
    if not cleaned or len(cleaned) > 5 or any(v < 1 or v > 100 for v in cleaned):
        raise HTTPException(422, "Choose 1 to 5 alert levels between 1 and 100 percent")
    return cleaned
