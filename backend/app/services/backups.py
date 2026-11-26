"""Evidence backup / export (ZIP), generated in the background.

Employee-wise:  <Company>/<Employee ID - Name>/<FY>/<KPA>/<Month>/<files + Evidence Details.pdf>
                plus "Evidence Index.xlsx" and "Evidence Index.pdf" at the top.
KPA-wise:       <Company>/<FY>/<KPA>/<Employee ID - Name>/<files + Evidence Details.pdf>
                plus "KPA Evidence Register.xlsx" and "KPA Evidence Register.pdf".

A job runs in a background thread of the server process. Progress (files done / failed,
estimated size) is saved as it goes. When ready, the requester is notified (in the app,
and by email when a mail server is configured). The download link expires after the
company's link period; the file is removed after the retention period. A password, when
given, AES-encrypts the ZIP and is never stored. Every step is in the audit log.
"""
import io
import os
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from fastapi import HTTPException
from sqlalchemy import select, or_
from sqlalchemy.orm import sessionmaker
from app.core.config import settings
from app.models import (Organization, BackupJob, PerformanceEvidence, Employee, MonthlyPerformance, EmployeeKpaPlan,
                        AppraisalPeriod, AppraisalCycle, OrganizationNode, User, KpaDefinition)
from app.services import evidence_files
from app.services.audit import add as audit_add

DEFAULTS = {"link_hours": 24, "retention_days": 7, "password_required": False}
STATUSES = {"all", "submitted", "approved", "rejected", "pending"}
UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')


def backup_settings(org):
    saved = org.backup_settings or {}
    return {k: saved.get(k, v) for k, v in DEFAULTS.items()}


def base_dir() -> Path:
    # Next to the evidence folder (/var/lib/kpa/backups on the server); BACKUP_DIR overrides it.
    path = Path(os.environ.get("BACKUP_DIR") or Path(settings().evidence_dir).resolve().parent / "backups")
    path.mkdir(parents=True, exist_ok=True)
    return path


def clean(name, limit=80):
    return (UNSAFE.sub("-", str(name or "")).strip(" .") or "Unnamed")[:limit]


def system_request():
    return SimpleNamespace(state=SimpleNamespace(request_id=str(uuid.uuid4()), support_session_id=None), client=None, headers={})


def month_label(day):
    return day.strftime("%m %b %Y") if day else "No month"


def options(db, org):
    """Choices for the backup form (this company only)."""
    nodes = {n.id: n for n in db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == org.id))}
    employees = list(db.scalars(select(Employee).where(Employee.organization_id == org.id, Employee.deleted_at.is_(None)).order_by(Employee.full_name)))
    managers = {e.reporting_officer_id for e in employees if e.reporting_officer_id}
    from app.services.reporting import published_context
    from app.models import ReportingRelationship
    version, _ = published_context(db, SimpleNamespace(organization_id=org.id))
    if version:
        managers |= set(db.scalars(select(ReportingRelationship.manager_id).where(ReportingRelationship.structure_id == version.id)))
    people = [{"id": e.id, "number": e.employee_number, "name": e.full_name or e.employee_number,
               "department": nodes[e.department_id].name if e.department_id in nodes else "",
               "designation": nodes[e.designation_id].name if e.designation_id in nodes else ""} for e in employees]
    return {
        "employees": people,
        "managers": [p for p in people if p["id"] in managers],
        "departments": sorted([{"id": n.id, "name": n.name} for n in nodes.values() if n.kind == "department"], key=lambda x: x["name"]),
        "designations": sorted([{"id": n.id, "name": n.name} for n in nodes.values() if n.kind == "designation"], key=lambda x: x["name"]),
        "cycles": [{"id": c.id, "name": c.name} for c in db.scalars(select(AppraisalCycle).where(AppraisalCycle.organization_id == org.id).order_by(AppraisalCycle.start_date.desc()))],
        "kpas": [{"id": k.id, "code": k.code, "name": k.name} for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == org.id).order_by(KpaDefinition.code))],
        "modules": {"all": "All modules", "kpa": "KPA evidence", "appraisal": "Appraisal evidence", "pms": "PMS evidence"},
        "settings": backup_settings(org),
    }


def _reports_of(db, org_id, manager_id):
    """Employees whose reporting officer is manager_id (published chart, else Employee Master)."""
    from app.services.reporting import published_context
    from app.models import ReportingRelationship
    version, day = published_context(db, SimpleNamespace(organization_id=org_id))
    ids = set(db.scalars(select(Employee.id).where(Employee.organization_id == org_id, Employee.reporting_officer_id == manager_id)))
    if version:
        ids |= set(db.scalars(select(ReportingRelationship.employee_id).where(
            ReportingRelationship.structure_id == version.id, ReportingRelationship.manager_id == manager_id,
            ReportingRelationship.relationship_type == "REPORTING_OFFICER")))
    return ids


def select_evidence(db, org_id, kind, filters, opts):
    """Evidence rows matching the backup's filters and options."""
    f = filters or {}
    query = (select(PerformanceEvidence, Employee, EmployeeKpaPlan, AppraisalPeriod, AppraisalCycle, MonthlyPerformance)
             .join(Employee, Employee.id == PerformanceEvidence.employee_id)
             .join(MonthlyPerformance, MonthlyPerformance.id == PerformanceEvidence.monthly_id)
             .join(EmployeeKpaPlan, EmployeeKpaPlan.id == MonthlyPerformance.plan_id)
             .join(AppraisalPeriod, AppraisalPeriod.id == MonthlyPerformance.period_id)
             .join(AppraisalCycle, AppraisalCycle.id == AppraisalPeriod.cycle_id)
             .where(PerformanceEvidence.organization_id == org_id))
    if f.get("module") not in (None, "", "all"):
        query = query.where(PerformanceEvidence.module == f["module"])
    if f.get("employee_ids"):
        query = query.where(Employee.id.in_(f["employee_ids"]))
    if f.get("department_ids"):
        query = query.where(Employee.department_id.in_(f["department_ids"]))
    if f.get("designation_ids"):
        query = query.where(Employee.designation_id.in_(f["designation_ids"]))
    if f.get("manager_id"):
        query = query.where(Employee.id.in_(_reports_of(db, org_id, f["manager_id"]) or {"-"}))
    if f.get("cycle_id"):
        query = query.where(AppraisalCycle.id == f["cycle_id"])
    if f.get("date_from"):
        query = query.where(AppraisalPeriod.start_date >= f["date_from"])
    if f.get("date_to"):
        query = query.where(AppraisalPeriod.start_date <= f["date_to"])
    if f.get("kpa_ids"):
        query = query.where(EmployeeKpaPlan.kpa_id.in_(f["kpa_ids"]))
    status = f.get("status") or "all"
    if status == "approved":
        query = query.where(PerformanceEvidence.review_status == "Verified")
    elif status == "rejected":
        query = query.where(PerformanceEvidence.review_status == "Rejected")
    elif status == "pending":
        query = query.where(PerformanceEvidence.review_status == "Pending")
    elif status == "submitted":
        query = query.where(MonthlyPerformance.workflow_status.in_(("Submitted", "Resubmitted", "Under Review", "Approved", "Locked")))
    if not opts.get("include_deleted"):
        query = query.where(PerformanceEvidence.review_status != "Deleted", PerformanceEvidence.deleted_at.is_(None), PerformanceEvidence.stored_bytes > 0)
    if not opts.get("include_videos"):
        query = query.where(or_(PerformanceEvidence.media_type.is_(None), ~PerformanceEvidence.media_type.like("video/%")))
    return db.execute(query.order_by(Employee.employee_number, AppraisalPeriod.start_date, PerformanceEvidence.created_at)).all()


def _pdf(title, lines):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfgen import canvas
    out = io.BytesIO()
    pdf = canvas.Canvas(out, pagesize=A4)
    width, height = A4
    pdf.setTitle(title)
    y = height - 50
    pdf.setFont("Helvetica-Bold", 14); pdf.drawString(40, y, title[:90]); y -= 24
    pdf.setFont("Helvetica", 9)
    for line in lines:
        for part in (simpleSplit(line, "Helvetica", 9, width - 80) or [""]):
            if y < 40:
                pdf.showPage(); pdf.setFont("Helvetica", 9); y = height - 40
            pdf.drawString(40, y, part); y -= 13
    pdf.save()
    return out.getvalue()


def _workbook(title, headers, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    book = Workbook()
    sheet = book.active
    sheet.title = title[:31]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="152C4A")
    for row in rows:
        sheet.append([("'" + v) if isinstance(v, str) and v[:1] in "=+-@" else v for v in row])
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = 24
    sheet.freeze_panes = "A2"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def run(job_id, factory, password=None):
    """Build the ZIP for one job (called in a background thread)."""
    with factory() as db:
        job = db.get(BackupJob, job_id)
        org = db.get(Organization, job.organization_id)
        requester = db.get(User, job.requested_by)
        target = base_dir() / org.id / f"{job.id}.zip"
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".part")
        try:
            job.status, job.started_at = "Running", datetime.now(timezone.utc)
            rows = select_evidence(db, org.id, job.kind, job.filters, job.options)
            job.total_files = len(rows)
            job.estimated_bytes = sum(r[0].stored_bytes or 0 for r in rows)
            db.commit()
            personal = job.options.get("include_personal")
            nodes = {n.id: n.name for n in db.scalars(select(OrganizationNode).where(OrganizationNode.organization_id == org.id))}
            names = {u.id: u.full_name for u in db.scalars(select(User).where(User.organization_id == org.id))}
            company = clean(org.name)
            index, details, used = [], {}, set()
            if password:
                import pyzipper
                archive = pyzipper.AESZipFile(partial, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES)
                archive.setpassword(password.encode())
            else:
                import zipfile
                archive = zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True)
            with archive:
                for n, (ev, emp, plan, period, cycle, monthly) in enumerate(rows, 1):
                    who = clean(f"{emp.employee_number} - {emp.full_name or emp.employee_number}")
                    kpa = clean(plan.kpa_name or plan.kpa_code)
                    fy = clean(cycle.name)
                    folder = (f"{company}/{who}/{fy}/{kpa}/{month_label(period.start_date)}" if job.kind == "employee"
                              else f"{company}/{fy}/{kpa}/{who}")
                    name = clean(ev.file_name, 120)
                    if ev.document_version and ev.document_version > 1:
                        name = f"v{ev.document_version} - {name}"
                    path = f"{folder}/{name}"
                    counter = 2
                    while path.lower() in used:
                        path = f"{folder}/({counter}) {name}"; counter += 1
                    kept = evidence_files.available(ev)
                    try:
                        if kept:
                            if ev.storage_path:
                                archive.write(evidence_files.file_path(ev), path)
                            else:
                                archive.writestr(path, evidence_files.read_bytes(ev))
                            used.add(path.lower())
                            job.done_files += 1
                        # an erased file is listed in the index, not counted as failed
                    except OSError:
                        job.failed_files += 1
                        kept = False
                    uploaded_by = names.get(ev.created_by, "")
                    status = "Deleted" if (ev.review_status == "Deleted" or ev.deleted_at) else ("Approved" if ev.review_status == "Verified" else ev.review_status)
                    entry = [emp.employee_number, emp.full_name or "", plan.kpa_code, plan.kpa_name, cycle.name,
                             period.start_date.strftime("%b %Y") if period.start_date else "", ev.file_name,
                             ev.created_at.strftime("%d-%m-%Y %H:%M") if ev.created_at else "", uploaded_by,
                             ev.size or 0, status, path if kept else "(file not available)"]
                    if personal:
                        entry += [emp.email or "", emp.mobile or "", nodes.get(emp.department_id, ""), nodes.get(emp.designation_id, "")]
                    index.append(entry)
                    details.setdefault(folder, []).append(
                        f"{ev.file_name} | KPA {plan.kpa_code} {plan.kpa_name} | {period.start_date:%b %Y} | uploaded {entry[7]} by {uploaded_by} | "
                        f"{(ev.size or 0) // 1024} KB | {status}" + (f" | remarks: {ev.review_remarks}" if ev.review_remarks else "") +
                        (f" | SHA-256 {ev.sha256}" if ev.sha256 else ""))
                    if n % 10 == 0:
                        db.commit()
                for folder, lines in details.items():
                    archive.writestr(f"{folder}/Evidence Details.pdf", _pdf("Evidence Details — " + folder.split("/")[-1], lines))
                headers = ["Employee ID", "Employee name", "KPA code", "KPA name", "Financial year", "Month", "Evidence file name",
                           "Upload date", "Uploaded by", "File size (bytes)", "Approval status", "Path in this ZIP"]
                if personal:
                    headers += ["Email", "Mobile", "Department", "Designation"]
                title = "Evidence Index" if job.kind == "employee" else "KPA Evidence Register"
                archive.writestr(f"{company}/{title}.xlsx", _workbook(title, headers, index))
                archive.writestr(f"{company}/{title}.pdf", _pdf(f"{title} — {org.name}",
                                 [" | ".join(str(v) for v in row[:11]) for row in index] or ["No evidence matched the selection."]))
            os.replace(partial, target)
            settings_ = backup_settings(org)
            now = datetime.now(timezone.utc)
            job.status, job.finished_at, job.file_path = "Ready", now, target.relative_to(base_dir()).as_posix()
            job.size_bytes, job.encrypted = target.stat().st_size, bool(password)
            job.expires_at = now + timedelta(hours=int(settings_["link_hours"]))
            job.delete_after = now + timedelta(days=int(settings_["retention_days"]))
            audit_add(db, system_request(), org.id, job.requested_by, "backup.generated", "BackupJob", job.id,
                      new={"files": job.done_files, "failed": job.failed_files, "bytes": job.size_bytes, "encrypted": job.encrypted})
            _tell(db, org, requester, job, f"Your evidence backup is ready ({job.done_files} file{'' if job.done_files == 1 else 's'}). It can be downloaded until {job.expires_at:%d %b %Y %H:%M} UTC.")
            db.commit()
        except Exception as exc:  # the job must end in a clear state
            db.rollback()
            job = db.get(BackupJob, job_id)
            job.status, job.finished_at, job.error = "Failed", datetime.now(timezone.utc), type(exc).__name__ + ": " + str(exc)[:300]
            try:
                partial.unlink(missing_ok=True)
            except OSError:
                pass
            audit_add(db, system_request(), job.organization_id, job.requested_by, "backup.failed", "BackupJob", job.id, new={"error": job.error})
            db.commit()


def _tell(db, org, requester, job, message):
    from app.services.tenancy import notify
    audience, target = ("platform", None) if requester and requester.is_super_admin else ("company_admin", org.id)
    notify(db, target, audience, "backup_ready", "Evidence backup ready", f"{org.name}: {message}", once_per_day=False)
    cfg = settings()
    if cfg.smtp_host and requester and requester.email and "@" in requester.email:
        import smtplib
        from email.message import EmailMessage
        mail = EmailMessage()
        mail["From"], mail["To"], mail["Subject"] = cfg.smtp_from, requester.email, "Evidence backup ready"
        mail.set_content(message + "\nSign in and open Evidence Backup to download it.")
        try:
            with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                if cfg.smtp_username:
                    smtp.login(cfg.smtp_username, cfg.smtp_password)
                smtp.send_message(mail)
        except (OSError, smtplib.SMTPException):
            pass  # the in-app notification is still there


def start(db, job, password=None):
    """Run the job in the background (or at once in tests)."""
    db.commit()
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    if os.environ.get("KPA_BACKUP_SYNC") == "1":
        run(job.id, factory, password)
        db.expire_all()
    else:
        threading.Thread(target=run, args=(job.id, factory, password), daemon=True, name=f"backup-{job.id}").start()


def tidy(db, job):
    """Expire links, remove files after retention, and fail jobs interrupted by a restart."""
    now = datetime.now(timezone.utc)
    aware = lambda v: v if v is None or v.tzinfo else v.replace(tzinfo=timezone.utc)
    changed = False
    if job.status in ("Queued", "Running") and aware(job.created_at) < now - timedelta(hours=6):
        job.status, job.error, job.finished_at = "Failed", "Interrupted (the server restarted while it was running)", now
        changed = True
    if job.status == "Ready" and job.expires_at and aware(job.expires_at) < now:
        job.status = "Link expired"
        audit_add(db, system_request(), job.organization_id, None, "backup.link_expired", "BackupJob", job.id)
        changed = True
    if job.status in ("Ready", "Link expired") and job.delete_after and aware(job.delete_after) < now:
        remove_file(job)
        job.status = "Removed"
        audit_add(db, system_request(), job.organization_id, None, "backup.removed_after_retention", "BackupJob", job.id)
        changed = True
    return changed


def remove_file(job):
    if job.file_path:
        try:
            (base_dir() / job.file_path).unlink(missing_ok=True)
        except OSError:
            pass


def view(db, job):
    who = db.get(User, job.requested_by)
    org = db.get(Organization, job.organization_id)
    return {"id": job.id, "company": org.name if org else "", "company_id": job.organization_id, "kind": job.kind,
            "requested_by": who.full_name if who else "", "status": job.status, "filters": job.filters, "options": job.options,
            "total_files": job.total_files, "done_files": job.done_files, "failed_files": job.failed_files,
            "estimated_bytes": job.estimated_bytes, "size_bytes": job.size_bytes, "encrypted": job.encrypted, "error": job.error,
            "created_at": job.created_at, "finished_at": job.finished_at, "expires_at": job.expires_at,
            "delete_after": job.delete_after, "downloads": job.downloads}
