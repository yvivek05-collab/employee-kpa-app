"""Target Management (2026-11-17): annual targets for every KPA already assigned to an employee.

One target per Employee + Financial Year + KPA line (unique constraint, checked here as well).
Status: Not Set (no row) → Draft → Submitted → Approved, or Returned for Correction → Draft again.
* Company administrators (performance.manage, organisation) enter, save as draft, save all and submit.
* The employee's reviewers (reporting officer / department head / administrators) approve or return.
* The employee and their reviewers can view targets and supporting documents.
Supporting documents are stored like KPA evidence (evidence folder, type and malware checks).
Every change is written to annual_kpa_target_history (append-only) and the audit log.
"""
from __future__ import annotations

from pathlib import PurePath

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import select, or_

from app.api.v1.auth import ok
from app.core.permissions import current_user
from app.db.base import utcnow
from app.db.session import get_db
from app.models import (
    AnnualTarget, AnnualTargetDocument, AnnualTargetHistory, AppraisalCycle, Employee, EmployeeKpaPlan, User,
)
from app.schemas.foundation import Input
from app.services import performance as perf
from app.services.audit import record

router = APIRouter(prefix="/performance/targets/annual", tags=["Annual targets"])
LOCKED = ("Submitted", "Approved")


def _cycle(db, user, cycle_id):
    cycle = db.get(AppraisalCycle, cycle_id)
    if not cycle or cycle.organization_id != user.organization_id:
        raise HTTPException(404, "Financial year not found")
    return cycle


def _employee(db, user, employee_id):
    from app.services.workflow import visible_employee_ids
    e = db.get(Employee, employee_id)
    if not e or e.organization_id != user.organization_id or e.deleted_at or employee_id not in visible_employee_ids(db, user):
        raise HTTPException(404, "Employee not found")
    return e


def _plans(db, user, employee_id, cycle):
    from app.services.plan_scope import year_plans
    return year_plans(db, user, db.scalars(select(EmployeeKpaPlan).where(
        EmployeeKpaPlan.organization_id == user.organization_id, EmployeeKpaPlan.employee_id == employee_id,
        EmployeeKpaPlan.effective_from <= cycle.end_date,
        or_(EmployeeKpaPlan.effective_to.is_(None), EmployeeKpaPlan.effective_to >= cycle.start_date)).order_by(EmployeeKpaPlan.kpa_code)))


def _can_edit(user):
    return perf.is_admin(user)


def _can_decide(db, user, employee_id):
    from app.services.workflow import can_review
    return perf.is_admin(user) or can_review(db, user, employee_id)


def _snap(t: AnnualTarget):
    return {"target": t.target, "remarks": t.remarks, "status": t.status}


def _history(db, user, t, action, old, reason=None):
    db.add(AnnualTargetHistory(target_id=t.id, action=action, old=old, new=_snap(t), reason=reason, actor_id=user.id))


def _who(db, user_id):
    u = db.get(User, user_id) if user_id else None
    return u.full_name if u else None


def _doc(db, d: AnnualTargetDocument):
    return {"id": d.id, "file_name": d.file_name, "media_type": d.media_type, "size": d.size,
            "uploaded_by": _who(db, d.created_by), "uploaded_at": d.created_at.isoformat() if d.created_at else None}


@router.get("")
def annual_targets(employee_id: str, cycle_id: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    cycle = _cycle(db, user, cycle_id)
    e = _employee(db, user, employee_id)
    plans = _plans(db, user, employee_id, cycle)
    targets = {t.plan_id: t for t in db.scalars(select(AnnualTarget).where(AnnualTarget.employee_id == employee_id, AnnualTarget.cycle_id == cycle.id))}
    docs: dict[str, list] = {}
    if targets:
        for d in db.scalars(select(AnnualTargetDocument).where(AnnualTargetDocument.target_id.in_([t.id for t in targets.values()]),
                                                               AnnualTargetDocument.deleted_at.is_(None)).order_by(AnnualTargetDocument.created_at)):
            docs.setdefault(d.target_id, []).append(_doc(db, d))
    from app.models import EmployeeRoleTarget
    links = {l.plan_id: l for l in db.scalars(select(EmployeeRoleTarget).where(
        EmployeeRoleTarget.employee_id == employee_id, EmployeeRoleTarget.cycle_id == cycle.id))}
    rows = []
    for p in plans:
        t = targets.get(p.id)
        link = links.get(p.id)
        rows.append({"plan_id": p.id, "kpa_id": p.kpa_id, "kpa_code": p.kpa_code, "kpa_name": p.kpa_name, "unit": p.unit_name,
                     "value_type": p.value_type, "weightage": p.weightage,
                     "target_id": t.id if t else None, "target": t.target if t else None, "remarks": t.remarks if t else None,
                     "status": t.status if t else "Not Set", "return_reason": t.return_reason if t else None,
                     "version": t.version if t else None,
                     "updated_by": _who(db, t.updated_by) if t else None, "updated_at": t.updated_at.isoformat() if t and t.updated_at else None,
                     "documents": docs.get(t.id, []) if t else [],
                     # Inherited from the Role–KPA–Target Master (locked): Role / Exception / Legacy.
                     "source": link.source if link else None, "frequency": link.frequency if link else None,
                     "master_version": link.revision_no if link else None})
    return ok({"employee": {"id": e.id, "name": e.full_name or e.employee_number, "employee_number": e.employee_number},
               "cycle": {"id": cycle.id, "name": cycle.name}, "rows": rows,
               "can_edit": _can_edit(user), "can_decide": _can_decide(db, user, employee_id)})


class TargetItem(Input):
    plan_id: str
    target: str | None = Field(default=None, max_length=200)
    remarks: str | None = Field(default=None, max_length=2000)


class SaveIn(Input):
    employee_id: str
    cycle_id: str
    items: list[TargetItem] = Field(min_length=1, max_length=500)
    submit: bool = False


def _get_or_create(db, user, employee_id, cycle, plan):
    t = db.scalar(select(AnnualTarget).where(AnnualTarget.employee_id == employee_id, AnnualTarget.cycle_id == cycle.id,
                                             AnnualTarget.plan_id == plan.id).with_for_update())
    if t:
        return t, False
    t = AnnualTarget(organization_id=user.organization_id, employee_id=employee_id, cycle_id=cycle.id, plan_id=plan.id,
                     kpa_id=plan.kpa_id, status="Draft", created_by=user.id, updated_by=user.id)
    db.add(t)
    db.flush()
    return t, True


@router.post("/save")
def save_targets(body: SaveIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Save one target or all targets as draft; with submit=true the saved targets are submitted."""
    if not _can_edit(user):
        raise HTTPException(403, "Only a company administrator can enter targets")
    perf.lock(db, user)
    cycle = _cycle(db, user, body.cycle_id)
    _employee(db, user, body.employee_id)
    plans = {p.id: p for p in _plans(db, user, body.employee_id, cycle)}
    if len({i.plan_id for i in body.items}) != len(body.items):
        raise HTTPException(422, "Each KPA can appear only once (duplicate target entry)")
    saved, submitted, skipped = 0, 0, []
    for item in body.items:
        plan = plans.get(item.plan_id)
        if not plan:
            raise HTTPException(422, "This KPA is not assigned to the employee in the selected financial year")
        value = (item.target or "").strip() or None
        from app.services import role_targets
        from app.services.project_kpa import managed_plan
        if role_targets.master_managed(db, plan.id, cycle.id) or managed_plan(db, plan.id, cycle.id):
            skipped.append(plan.kpa_code)  # inherited from the Role–KPA–Target Master: locked
            continue
        if value is not None:
            perf.validate_value(plan, value)
        t, created = _get_or_create(db, user, body.employee_id, cycle, plan)
        if t.status in LOCKED:
            skipped.append(plan.kpa_code)
            continue
        old = None if created else _snap(t)
        changed = created or value != t.target or (item.remarks or None) != t.remarks or (body.submit and value)
        if not changed:
            continue
        t.target, t.remarks = value, (item.remarks or "").strip() or None
        t.updated_by = user.id
        action = "created" if created else "updated"
        if t.status == "Returned":
            t.status = "Draft"
        if body.submit and value:
            t.status, t.submitted_by, t.submitted_at = "Submitted", user.id, utcnow()
            submitted += 1
            action = "submitted"
        db.flush()
        _history(db, user, t, action, old)
        record(db, request, user, f"target.annual_{action}", t, old=old, new={**_snap(t), "kpa": plan.kpa_code})
        saved += 1
    msg = f"{saved} target(s) saved" + (f", {submitted} submitted" if submitted else " as draft")
    if skipped:
        msg += f". {len(skipped)} submitted / approved target(s) were not changed: {', '.join(skipped[:8])}"
    return ok({"saved": saved, "submitted": submitted, "skipped": skipped}, msg)


class DecisionIn(Input):
    reason: str | None = Field(default=None, max_length=2000)
    version: int | None = None


def _target(db, user, key):
    t = db.get(AnnualTarget, key)
    if not t or t.organization_id != user.organization_id:
        raise HTTPException(404, "Target not found")
    _employee(db, user, t.employee_id)
    return t


@router.post("/{key}/{action}")
def decide(key: str, action: str, body: DecisionIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    if action not in ("submit", "approve", "return", "reopen"):
        raise HTTPException(404, "Unknown action")
    perf.lock(db, user)
    t = _target(db, user, key)
    if body.version is not None and body.version != t.version:
        raise HTTPException(409, "This target was changed by someone else. Reload and try again.")
    from app.services import role_targets
    role_targets.refuse_if_managed(db, t.plan_id, t.cycle_id)
    old = _snap(t)
    if action == "submit":
        if not _can_edit(user):
            raise HTTPException(403, "Only a company administrator can submit targets")
        if t.status not in ("Draft", "Returned") or not t.target:
            raise HTTPException(409, "Enter the target and save it as draft before submitting")
        t.status, t.submitted_by, t.submitted_at = "Submitted", user.id, utcnow()
    else:
        if not _can_decide(db, user, t.employee_id):
            raise HTTPException(403, "Only the employee's reviewer or an administrator can approve or return targets")
        if t.employee_id == user.employee_id and not user.is_super_admin:
            raise HTTPException(403, "You cannot approve or return your own target")
        if action == "approve":
            if t.status != "Submitted":
                raise HTTPException(409, "Only submitted targets can be approved")
            t.status, t.return_reason = "Approved", None
        elif action == "return":
            if t.status not in ("Submitted", "Approved"):
                raise HTTPException(409, "Only submitted or approved targets can be returned")
            if not body.reason or len(body.reason.strip()) < 3:
                raise HTTPException(422, "Enter the correction needed (at least 3 characters)")
            t.status, t.return_reason = "Returned", body.reason.strip()
        else:  # reopen = return an approved target for correction (administrators)
            raise HTTPException(404, "Use Return for correction")
        t.decided_by, t.decided_at = user.id, utcnow()
    t.updated_by = user.id
    db.flush()
    _history(db, user, t, action if action != "return" else "returned", old, body.reason)
    record(db, request, user, f"target.annual_{action}", t, old=old, new={**_snap(t), "reason": body.reason})
    labels = {"submit": "Target submitted", "approve": "Target approved", "return": "Target returned for correction"}
    return ok({"status": t.status, "version": t.version}, labels[action])


@router.get("/{key}/history")
def target_history(key: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    t = _target(db, user, key)
    return ok([{"action": h.action, "old": h.old, "new": h.new, "reason": h.reason, "by": _who(db, h.actor_id),
                "at": h.created_at.isoformat()} for h in db.scalars(select(AnnualTargetHistory).where(
                    AnnualTargetHistory.target_id == t.id).order_by(AnnualTargetHistory.created_at.desc()))])


# ------------------------------------------------------------------ supporting documents
@router.post("/plan/{plan_id}/documents", status_code=201)
async def upload_document(plan_id: str, request: Request, cycle_id: str = Query(), filename: str = Query(min_length=1, max_length=240),
                          user=Depends(current_user), db=Depends(get_db, scope="function")):
    if not _can_edit(user):
        raise HTTPException(403, "Only a company administrator can upload target documents")
    from app.services import evidence_rules, evidence_files, storage
    perf.lock(db, user)
    cycle = _cycle(db, user, cycle_id)
    plan = db.get(EmployeeKpaPlan, plan_id)
    if not plan or plan.organization_id != user.organization_id:
        raise HTTPException(404, "KPA not found")
    _employee(db, user, plan.employee_id)
    filename = PurePath(filename.replace("\\", "/")).name
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    rules = evidence_rules.for_upload(db, user.organization_id, extension, "kpa", plan.kpa_id)
    t, created = _get_or_create(db, user, plan.employee_id, cycle, plan)
    if t.status == "Approved":
        raise HTTPException(409, "The target is approved. Return it for correction before adding documents.")
    upload = await evidence_files.Upload().receive(request.stream(), rules["max_bytes"])
    try:
        if not upload.size:
            raise HTTPException(422, "File is empty")
        if not evidence_files.detected_ok(extension, upload.head):
            raise HTTPException(422, "The file's content does not match its type (." + extension + "). Upload the original file.")
        storage.check_upload(db, user.organization_id, upload.size)
        scan_status = evidence_files.scan(upload.path)
        if scan_status == "infected":
            raise HTTPException(422, "This file failed the security (malware) scan and was not uploaded.")
        doc = AnnualTargetDocument(organization_id=user.organization_id, target_id=t.id, employee_id=plan.employee_id,
                                   file_name=filename, media_type=rules["mime"], size=upload.size, stored_bytes=upload.size,
                                   sha256=upload.sha.hexdigest(), scan_status=scan_status, created_by=user.id, updated_by=user.id)
        db.add(doc)
        db.flush()
        doc.storage_path = upload.keep(user.organization_id, doc.id)
        db.flush()
    finally:
        upload.discard()
    if created:
        _history(db, user, t, "created", None)
    _history(db, user, t, "document_added", None, filename)
    record(db, request, user, "target.annual_document_added", doc, new={"file_name": filename, "size": doc.size, "kpa": plan.kpa_code})
    return ok(_doc(db, doc), "Document uploaded")


def _document(db, user, key):
    d = db.get(AnnualTargetDocument, key)
    if not d or d.organization_id != user.organization_id or d.deleted_at:
        raise HTTPException(404, "Document not found")
    _employee(db, user, d.employee_id)
    return d


@router.get("/documents/{key}/download")
def download_document(key: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files
    return evidence_files.response(_document(db, user, key))


@router.get("/documents/{key}/preview")
def preview_document(key: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files
    d = _document(db, user, key)
    if d.media_type not in evidence_files.PREVIEWABLE:
        raise HTTPException(415, "This file type cannot be previewed. Download it instead.")
    return evidence_files.response(d, inline=True)


@router.delete("/documents/{key}")
def delete_document(key: str, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    """Remove a supporting document from the target (the entry and its history are kept)."""
    if not _can_edit(user):
        raise HTTPException(403, "Only a company administrator can remove target documents")
    d = _document(db, user, key)
    t = db.get(AnnualTarget, d.target_id)
    if t.status in LOCKED:
        raise HTTPException(409, "Documents of a submitted or approved target cannot be removed")
    d.deleted_at, d.deleted_by = utcnow(), user.id
    _history(db, user, t, "document_removed", None, d.file_name)
    record(db, request, user, "target.annual_document_removed", d, old={"file_name": d.file_name})
    return ok({"id": d.id}, "Document removed")
