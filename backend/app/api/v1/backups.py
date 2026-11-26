"""Evidence backup / export.

The platform Super Admin can back up any company; a Company Admin only their own company,
within the controls the Super Admin set (generate, download, personal details,
deleted / archived evidence, videos). Every request, generation, download, expiry and
deletion is in the audit log.

Downloading: the signed-in admin asks for a short-lived link (POST .../link) and the
browser then fetches the file directly, so large ZIPs never pass through page memory.
"""
from datetime import datetime, timedelta, timezone
from typing import Literal
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import FileResponse
from pydantic import Field, model_validator
from sqlalchemy import select
from app.api.v1.auth import ok
from app.core.config import settings
from app.core.permissions import current_user
from app.db.session import get_db
from app.models import Organization, BackupJob, User
from app.schemas.foundation import Input
from app.services import backups, tenancy
from app.services.audit import add as audit_add

router = APIRouter(prefix="/backups", tags=["Evidence backup"])


def backup_admin(user=Depends(current_user)):
    from app.services.performance import is_admin
    if not (user.is_super_admin or is_admin(user)):
        raise HTTPException(403, "Company Admin access is required")
    return user


def controls(db, user, org):
    """What this user may do for this company's backups."""
    if user.is_super_admin:
        return {k: True for k in ("backup_generate", "backup_download", "backup_personal", "backup_deleted", "backup_videos")}
    c = tenancy.admin_controls(org)
    return {k: c[k] for k in ("backup_generate", "backup_download", "backup_personal", "backup_deleted", "backup_videos")}


def target_company(db, user, company_id):
    if user.is_super_admin:
        if not company_id:
            raise HTTPException(422, "Choose a company")
        org = db.get(Organization, company_id)
        if not org:
            raise HTTPException(404, "Company not found")
        return org
    if company_id and company_id != user.organization_id:
        raise HTTPException(403, "You can back up only your own company")
    return db.get(Organization, user.organization_id)


def job_for(db, user, key):
    job = db.get(BackupJob, key)
    if not job or (not user.is_super_admin and job.organization_id != user.organization_id):
        raise HTTPException(404, "Backup not found")
    return job


class Filters(Input):
    employee_ids: list[str] = Field(default_factory=list, max_length=5000)
    department_ids: list[str] = Field(default_factory=list, max_length=500)
    designation_ids: list[str] = Field(default_factory=list, max_length=500)
    manager_id: str | None = None
    kpa_ids: list[str] = Field(default_factory=list, max_length=1000)
    cycle_id: str | None = None
    date_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    module: Literal["all", "kpa", "appraisal", "pms"] = "all"
    status: Literal["all", "submitted", "approved", "rejected", "pending"] = "all"

    @model_validator(mode="after")
    def valid(self):
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise ValueError("The end date cannot be before the start date")
        return self


class BackupInput(Input):
    company_id: str | None = None
    kind: Literal["employee", "kpa"]
    filters: Filters = Field(default_factory=Filters)
    include_personal: bool = False
    include_deleted: bool = False
    include_videos: bool = True
    password: str | None = Field(default=None, max_length=128)

    @model_validator(mode="after")
    def valid(self):
        if self.password is not None and self.password != "" and len(self.password) < 8:
            raise ValueError("The ZIP password must have at least 8 characters")
        return self


@router.get("/options")
def backup_options(company_id: str | None = None, user=Depends(backup_admin), db=Depends(get_db, scope="function")):
    org = target_company(db, user, company_id)
    data = backups.options(db, org)
    data["controls"] = controls(db, user, org)
    return ok(data)


@router.get("")
def list_backups(company_id: str | None = None, user=Depends(backup_admin), db=Depends(get_db, scope="function")):
    query = select(BackupJob).order_by(BackupJob.created_at.desc()).limit(200)
    if not user.is_super_admin:
        query = query.where(BackupJob.organization_id == user.organization_id)
    elif company_id:
        query = query.where(BackupJob.organization_id == company_id)
    rows = list(db.scalars(query))
    for job in rows:
        backups.tidy(db, job)
    db.flush()
    return ok([backups.view(db, job) for job in rows])


@router.post("", status_code=202)
def create_backup(data: BackupInput, request: Request, user=Depends(backup_admin), db=Depends(get_db, scope="function")):
    org = target_company(db, user, data.company_id)
    allowed = controls(db, user, org)
    if not allowed["backup_generate"]:
        raise HTTPException(403, "Generating evidence backups is not available to your company's administrators.")
    for option, key, label in (("include_personal", "backup_personal", "employee personal details"),
                               ("include_deleted", "backup_deleted", "deleted / archived evidence"),
                               ("include_videos", "backup_videos", "videos")):
        if getattr(data, option) and not allowed[key]:
            raise HTTPException(403, f"Including {label} in backups is not permitted for your company.")
    password = data.password or None
    if backups.backup_settings(org)["password_required"] and not password:
        raise HTTPException(422, "A ZIP password is required for this company's backups")
    running = select(BackupJob.id).where(BackupJob.organization_id == org.id, BackupJob.status.in_(("Queued", "Running")))
    if len(list(db.scalars(running))) >= 2:
        raise HTTPException(409, "Two backups are already being prepared for this company. Wait for one to finish.")
    filters = {k: v for k, v in data.filters.model_dump().items() if v not in (None, "", [], "all")}
    options = {"include_personal": data.include_personal, "include_deleted": data.include_deleted,
               "include_videos": data.include_videos, "password": bool(password)}
    rows = backups.select_evidence(db, org.id, data.kind, filters, options)
    job = BackupJob(organization_id=org.id, requested_by=user.id, kind=data.kind, filters=filters, options=options,
                    status="Queued", total_files=len(rows), estimated_bytes=sum(r[0].stored_bytes or 0 for r in rows),
                    created_at=datetime.now(timezone.utc))
    db.add(job)
    db.flush()
    audit_add(db, request, org.id, user.id, "backup.requested", "BackupJob", job.id,
              new={"kind": data.kind, "filters": filters, "options": options, "files": job.total_files})
    backups.start(db, job, password)
    db.refresh(job)
    return ok(backups.view(db, job))


@router.post("/{key}/link")
def download_link(key: str, request: Request, user=Depends(backup_admin), db=Depends(get_db, scope="function")):
    job = job_for(db, user, key)
    if not controls(db, user, db.get(Organization, job.organization_id))["backup_download"]:
        raise HTTPException(403, "Downloading evidence backups is not available to your company's administrators.")
    backups.tidy(db, job)
    if job.status != "Ready":
        raise HTTPException(410, "This backup can no longer be downloaded" if job.status in ("Link expired", "Removed", "Deleted")
                            else "This backup is not ready yet")
    ticket = jwt.encode({"sub": user.id, "job": job.id, "p": "backup-download",
                         "exp": datetime.now(timezone.utc) + timedelta(minutes=2)}, settings().jwt_secret, algorithm="HS256")
    return ok({"url": f"/api/v1/backups/{job.id}/download?ticket={ticket}"})


@router.get("/{key}/download")
def download(key: str, request: Request, ticket: str = Query(max_length=2000), db=Depends(get_db, scope="function")):
    try:
        claims = jwt.decode(ticket, settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "This download link has expired. Start the download again.")
    if claims.get("p") != "backup-download" or claims.get("job") != key:
        raise HTTPException(401, "Invalid download link")
    user = db.get(User, claims["sub"])
    job = db.get(BackupJob, key)
    if not user or not user.is_active or not job or (not user.is_super_admin and job.organization_id != user.organization_id):
        raise HTTPException(404, "Backup not found")
    backups.tidy(db, job)
    path = backups.base_dir() / (job.file_path or "-")
    if job.status != "Ready" or not path.is_file():
        db.commit()
        raise HTTPException(410, "This backup can no longer be downloaded")
    job.downloads += 1
    audit_add(db, request, job.organization_id, user.id, "backup.downloaded", "BackupJob", job.id, new={"download": job.downloads})
    db.commit()
    org = db.get(Organization, job.organization_id)
    name = f"{backups.clean(org.code)} evidence backup {job.kind}-wise {job.created_at:%Y-%m-%d %H%M}.zip"
    return FileResponse(path, media_type="application/zip", filename=name, headers={"Cache-Control": "no-store"})


@router.delete("/{key}")
def delete_backup(key: str, request: Request, user=Depends(backup_admin), db=Depends(get_db, scope="function")):
    job = job_for(db, user, key)
    if job.status in ("Queued", "Running"):
        raise HTTPException(409, "Wait for this backup to finish before deleting it")
    if job.status == "Deleted":
        return ok(backups.view(db, job))
    backups.remove_file(job)
    old = job.status
    job.status = "Deleted"
    audit_add(db, request, job.organization_id, user.id, "backup.deleted", "BackupJob", job.id, old={"status": old})
    db.flush()
    return ok(backups.view(db, job))
