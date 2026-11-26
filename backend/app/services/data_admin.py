"""Administrator data tools: download the audit log as Excel, and permanently delete
stored evidence files. The audit log itself can never be deleted; every export and
every evidence deletion is written to it."""
import io
import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select, func, or_
from app.models import (
    AuditLog,
    User,
    Employee,
    Organization,
    PerformanceEvidence,
    MonthlyPerformance,
    EmployeeKpaPlan,
    AppraisalPeriod,
)
from app.services.audit import record

MAX_CELL = 32000


def _zone(db, user):
    org = db.get(Organization, user.organization_id)
    try:
        return ZoneInfo(org.timezone or "Asia/Kolkata")
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def _range(zone, date_from, date_to):
    """Local calendar days -> aware datetimes [start, end)."""
    start = datetime.combine(date_from, time.min, zone) if date_from else None
    end = datetime.combine(date_to + timedelta(days=1), time.min, zone) if date_to else None
    if start and end and end <= start:
        raise HTTPException(422, "The 'to' date cannot be before the 'from' date")
    return start, end


def _cell(value):
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

    if value is None:
        return ""
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, default=str)
    value = ILLEGAL_CHARACTERS_RE.sub("", value)
    return value if len(value) <= MAX_CELL else value[:MAX_CELL] + " …(truncated)"


def audit_workbook(db, request, user, date_from=None, date_to=None, action=None, search=None, organization_id=None, before=None, log=True):
    """Excel of a company's audit entries (default: the user's company). `before` (aware
    datetime) limits it to entries older than that moment, used by the archive."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment

    org_id = organization_id or user.organization_id
    org = db.get(Organization, org_id)
    try:
        zone = ZoneInfo(org.timezone or "Asia/Kolkata")
    except Exception:
        zone = ZoneInfo("Asia/Kolkata")
    start, end = _range(zone, date_from, date_to)
    query = select(AuditLog).where(AuditLog.organization_id == org_id)
    if before:
        query = query.where(AuditLog.created_at < before)
    if start:
        query = query.where(AuditLog.created_at >= start)
    if end:
        query = query.where(AuditLog.created_at < end)
    if action:
        query = query.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    if search:
        term = f"%{search.strip()}%"
        query = query.where(or_(AuditLog.action.ilike(term), AuditLog.entity_type.ilike(term), AuditLog.entity_id.ilike(term)))
    rows = db.scalars(query.order_by(AuditLog.created_at.desc())).all()
    actors = {
        u.id: u
        for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows if r.user_id})))
    }
    book = Workbook()
    sheet = book.active
    sheet.title = "Audit Log"
    headers = ["Time (" + str(zone) + ")", "Action", "Entity", "Entity ID", "Done by", "Email",
               "IP address", "Old value", "New value", "Request ID"]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E79")
        cell.alignment = Alignment(vertical="center")
    for r in rows:
        actor = actors.get(r.user_id)
        when = r.created_at
        if when and when.tzinfo is None:
            when = when.replace(tzinfo=ZoneInfo("UTC"))
        sheet.append([
            when.astimezone(zone).replace(tzinfo=None) if when else None,
            r.action, r.entity_type, r.entity_id,
            _cell(actor.full_name if actor else None),
            _cell(actor.email if actor else None),
            r.ip_address, _cell(r.old_value), _cell(r.new_value), r.request_id,
        ])
    for row in sheet.iter_rows(min_row=2, max_col=1):
        row[0].number_format = "dd-mmm-yyyy hh:mm:ss"
    for column, width in zip("ABCDEFGHIJ", [21, 34, 22, 38, 26, 28, 16, 50, 50, 38]):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    if log:
        record(db, request, user, "audit.exported", user, new={
            "rows": len(rows), "from": date_from, "to": date_to, "action": action, "search": search})
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue(), len(rows)


def _evidence_query(db, user, date_from=None, date_to=None, search=None, include_deleted=False):
    zone = _zone(db, user)
    start, end = _range(zone, date_from, date_to)
    stored = PerformanceEvidence.stored_bytes
    query = (
        select(PerformanceEvidence, Employee, EmployeeKpaPlan, AppraisalPeriod, stored.label("stored"))
        .join(Employee, Employee.id == PerformanceEvidence.employee_id)
        .join(MonthlyPerformance, MonthlyPerformance.id == PerformanceEvidence.monthly_id)
        .join(EmployeeKpaPlan, EmployeeKpaPlan.id == MonthlyPerformance.plan_id)
        .join(AppraisalPeriod, AppraisalPeriod.id == MonthlyPerformance.period_id)
        .where(PerformanceEvidence.organization_id == user.organization_id)
    )
    if start:
        query = query.where(PerformanceEvidence.created_at >= start)
    if end:
        query = query.where(PerformanceEvidence.created_at < end)
    if not include_deleted:
        query = query.where(stored > 0)
    if search:
        term = f"%{search.strip()}%"
        query = query.where(or_(
            PerformanceEvidence.file_name.ilike(term), PerformanceEvidence.title.ilike(term),
            Employee.full_name.ilike(term), Employee.employee_number.ilike(term),
            EmployeeKpaPlan.kpa_name.ilike(term), EmployeeKpaPlan.kpa_code.ilike(term)))
    return query.order_by(PerformanceEvidence.created_at.desc())


def evidence_rows(db, user, **filters):
    rows = []
    for ev, emp, plan, period, stored in db.execute(_evidence_query(db, user, **filters)):
        rows.append({
            "id": ev.id,
            "employee_name": emp.full_name,
            "employee_number": emp.employee_number,
            "kpa_code": plan.kpa_code,
            "kpa_name": plan.kpa_name,
            "month": period.start_date.strftime("%b %Y") if period.start_date else None,
            "title": ev.title,
            "file_name": ev.file_name,
            "size": ev.size,
            "uploaded_at": ev.created_at,
            "status": "File deleted" if not stored else ev.review_status,
            "file_kept": bool(stored),
        })
    return rows


def delete_evidence_files(db, request, user, ids=None, date_from=None, date_to=None, search=None):
    """Permanently erase the stored files. The evidence entry stays (marked Deleted) so
    monthly records and history still show that evidence existed."""
    if ids:
        chosen = set(ids)
        rows = [r for r in evidence_rows(db, user, search=None) if r["id"] in chosen]
        if len(rows) != len(chosen):
            raise HTTPException(404, "Some evidence was not found or is already deleted")
    else:
        if not (date_from and date_to):
            raise HTTPException(422, "Choose evidence, or give both a from and a to date")
        rows = evidence_rows(db, user, date_from=date_from, date_to=date_to, search=search)
    if not rows:
        raise HTTPException(422, "No evidence files match")
    # Retention rule set by the Company Admin: files younger than N days cannot be erased.
    from app.models import Organization
    from app.services import evidence_files, evidence_rules
    keep_days = evidence_rules.company_rules(db, db.get(Organization, user.organization_id))["retention_days"]
    if keep_days:
        cutoff = datetime.now(timezone.utc) - timedelta(days=keep_days)
        young = [r for r in rows if _aware(r["uploaded_at"]) > cutoff]
        if young:
            raise HTTPException(409, f"{len(young)} of the selected files are less than {keep_days} days old and must be kept under your retention rule.")
    freed = 0
    stamp = datetime.now(_zone(db, user)).strftime("%d %b %Y %H:%M")
    for r in rows:
        ev = db.get(PerformanceEvidence, r["id"])
        freed += ev.stored_bytes or 0
        evidence_files.erase(ev)
        ev.review_status = "Deleted"
        ev.review_remarks = f"File permanently deleted by administrator on {stamp}"
        ev.updated_by = user.id
        record(db, request, user, "evidence.file_deleted", ev, old={
            "file_name": ev.file_name, "size": ev.size, "sha256": ev.sha256,
            "employee": r["employee_number"], "kpa": r["kpa_code"], "month": r["month"]})
    db.flush()
    return {"deleted": len(rows), "bytes_freed": freed}


def _aware(value):
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def ensure_file(row):
    """Downloads of an erased evidence file explain what happened instead of a checksum error."""
    from app.services import evidence_files
    if not evidence_files.available(row):
        raise HTTPException(410, "This evidence file was permanently deleted by an administrator")
