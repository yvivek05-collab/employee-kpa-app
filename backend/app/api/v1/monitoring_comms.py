"""Project Monitoring, stage 5: NoteSheet & Approval, Contacts and the notification bell.
Follows the draft's routers/comms.py and routers/notify.py. Participants are the company's
login users who hold NoteSheet access. E-mail alerts are not sent yet (no mail server is
configured); the bell lists everything awaiting the user."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select, func, or_
from app.api.v1.auth import ok
from app.api.v1.monitoring import Access, access, build_ctx, get_pair, pairs_for, serialize, settings_of
from app.core.permissions import scopes
from app.db.session import get_db
from app.models import (
    Organization, PmCapexPlan, PmContact, PmDprEntry, PmNotesheet, PmNotesheetAction, PmNotesheetFormat, PmNotesheetTrash,
    PmPlantAmrMonthly, PmProject, Project, User,
)
from app.schemas.foundation import Input
from app.services.audit import record as audit
from app.services import monitoring_rules as R
from app.services.monitoring_progress import active_plan_ids

router = APIRouter(prefix="/monitoring", tags=["Project Monitoring – communication"])
now = lambda: datetime.now(timezone.utc)  # noqa: E731
DEFAULT_FORMATS = [
    ("General Approval", "Subject: {subject}\n\n1. Background:\n\n2. Proposal:\n\n3. Financial implication:\n\n4. Approval sought:\n"),
    ("Extension of Time", "Project: {project}\n\n1. Original completion date:\n2. Revised completion date sought:\n3. Reasons for delay:\n4. Liquidated damages position:\n5. Recommendation:\n"),
    ("Financial Concurrence", "Project: {project}\n\n1. Sanctioned cost:\n2. Amount for concurrence:\n3. Budget head / CAPEX row:\n4. Justification:\n"),
]


# ------------------------------------------------------------------ participants
def has_ns(user) -> bool:
    if user.is_super_admin or "organization" in scopes(user, "admin.users"):
        return True
    return any(p.permission.code == "pm.notesheet.view" for g in user.grants for p in g.role.permissions)


def names_of(db, org) -> dict[str, str]:
    return {u.id: u.full_name for u in db.scalars(select(User).where(User.organization_id == org))}


@router.get("/participants")
def participants(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Active users of the company who can receive NoteSheets."""
    out = []
    for u in db.scalars(select(User).where(User.organization_id == a.user.organization_id, User.is_active.is_(True),
                                           User.is_super_admin.is_(False)).order_by(User.full_name)):
        if has_ns(u):
            out.append({"id": u.id, "name": u.full_name, "role": ", ".join(sorted({g.role.name for g in u.grants}))})
    return ok(out)


def target_user(db, a: Access, uid: str | None) -> User:
    u = db.get(User, uid or "")
    if not u or u.organization_id != a.user.organization_id or not u.is_active or not has_ns(u):
        raise HTTPException(422, "Recipient not found, inactive, or without NoteSheet access")
    if u.id == a.user.id:
        raise HTTPException(422, "Choose another participant")
    return u


# ------------------------------------------------------------------ NoteSheet
class NoteSheetIn(Input):
    format_id: str | None = None
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(default="", max_length=20000)
    project_id: str | None = None


class SendIn(Input):
    to_user: str
    comment: str = Field(default="", max_length=2000)


class ActIn(Input):
    action: Literal["forward", "approve", "reject", "send_back", "comment"]
    to_user: str | None = None
    comment: str = Field(default="", max_length=2000)


def ns_or_404(db, a: Access, nid) -> PmNotesheet:
    r = db.get(PmNotesheet, nid)
    if not r or r.organization_id != a.user.organization_id:
        raise HTTPException(404, "NoteSheet not found")
    return r


def involved(db, a: Access, ns: PmNotesheet) -> bool:
    uid = a.user.id
    if a.admin or ns.created_by == uid or ns.holder_id == uid:
        return True
    return db.scalar(select(PmNotesheetAction.id).where(PmNotesheetAction.notesheet_id == ns.id,
                                                         or_(PmNotesheetAction.from_id == uid, PmNotesheetAction.to_id == uid)).limit(1)) is not None


def log(db, a: Access, ns: PmNotesheet, action, to=None, comment=""):
    db.add(PmNotesheetAction(notesheet_id=ns.id, at=now(), from_id=a.user.id, to_id=to, action=action, comment=comment.strip()))
    ns.updated_at = now()


def purge_trash(db, a: Access):
    days = int(settings_of(db, a.user.organization_id).notesheet_retention_days or 30)
    cutoff = now() - timedelta(days=days)
    for t in db.scalars(select(PmNotesheetTrash).where(PmNotesheetTrash.user_id == a.user.id, PmNotesheetTrash.purged.is_(False),
                                                       PmNotesheetTrash.trashed_at < cutoff)):
        t.purged = True
    db.flush()


def iso(d):
    return d.isoformat() if d else None


def summary(r: PmNotesheet, names) -> dict:
    return {"id": r.id, "ref_no": r.ref_no, "subject": r.subject, "status": r.status, "created_by": names.get(r.created_by),
            "holder": names.get(r.holder_id), "holder_id": r.holder_id, "project_id": r.project_id,
            "updated_at": iso(r.updated_at), "created_at": iso(r.created_at)}


def ensure_formats(db, org):
    if not db.scalar(select(PmNotesheetFormat.id).where(PmNotesheetFormat.organization_id == org).limit(1)):
        for nm, tpl in DEFAULT_FORMATS:
            db.add(PmNotesheetFormat(organization_id=org, name=nm, template=tpl, active=True))
        db.flush()


@router.get("/notesheets/formats")
def formats(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("notesheet", "view")
    ensure_formats(db, a.user.organization_id)
    return ok([{"id": f.id, "name": f.name, "template": f.template} for f in db.scalars(
        select(PmNotesheetFormat).where(PmNotesheetFormat.organization_id == a.user.organization_id, PmNotesheetFormat.active.is_(True))
        .order_by(PmNotesheetFormat.name))])


@router.get("/notesheets/backup/export")
def backup_export(request: Request, format: Literal["json", "csv"] = "json", a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Backup: every NoteSheet the user is involved in (incl. trashed), with full history."""
    a.need("notesheet", "view")
    names = names_of(db, a.user.organization_id)
    rows = [r for r in db.scalars(select(PmNotesheet).where(PmNotesheet.organization_id == a.user.organization_id).order_by(PmNotesheet.created_at))
            if involved(db, a, r)]
    data = []
    for r in rows:
        hist = [{"at": iso(x.at), "action": x.action, "from": names.get(x.from_id), "to": names.get(x.to_id), "comment": x.comment}
                for x in db.scalars(select(PmNotesheetAction).where(PmNotesheetAction.notesheet_id == r.id).order_by(PmNotesheetAction.at))]
        data.append({"ref_no": r.ref_no, "subject": r.subject, "status": r.status, "body": r.body,
                     "created_by": names.get(r.created_by), "created_at": iso(r.created_at), "history": hist})
    audit(db, request, a.user, "monitoring.notesheet_backup", db.get(Organization, a.user.organization_id), new={"count": len(data), "format": format})
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    if format == "json":
        return Response(json.dumps({"exported_at": iso(now()), "by": a.name, "notesheets": data}, indent=2, ensure_ascii=False),
                        media_type="application/json", headers={"Content-Disposition": f'attachment; filename="NoteSheet_backup_{stamp}.json"'})
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Ref no.", "Subject", "Status", "Created by", "Created at", "When", "Action", "From", "To", "Comment"])
    for n in data:
        for h in n["history"] or [{}]:
            w.writerow([n["ref_no"], n["subject"], n["status"], n["created_by"], n["created_at"], h.get("at"), h.get("action"), h.get("from"), h.get("to"), h.get("comment")])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="NoteSheet_backup_{stamp}.csv"'})


@router.get("/notesheets")
def mailbox(box: Literal["inbox", "sent", "drafts", "all", "trash", "backup"] = "inbox", a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("notesheet", "view")
    purge_trash(db, a)
    uid, org = a.user.id, a.user.organization_id
    names = names_of(db, org)
    trashed = {t.notesheet_id: t.purged for t in db.scalars(select(PmNotesheetTrash).where(PmNotesheetTrash.user_id == uid))}
    rows = list(db.scalars(select(PmNotesheet).where(PmNotesheet.organization_id == org).order_by(PmNotesheet.updated_at.desc())))
    acted = set(db.scalars(select(PmNotesheetAction.notesheet_id).where(PmNotesheetAction.from_id == uid, PmNotesheetAction.action != "Created")))
    out = []
    for r in rows:
        t = trashed.get(r.id)
        if box == "backup":
            if t is not True and involved(db, a, r):
                out.append({**summary(r, names), "trashed": t is False})
            continue
        if box == "trash":
            if t is False:
                out.append(summary(r, names))
            continue
        if t is not None:
            continue
        if box == "inbox" and r.holder_id == uid and r.status in ("Pending", "Returned"):
            out.append(summary(r, names))
        elif box == "drafts" and r.created_by == uid and r.status == "Draft":
            out.append(summary(r, names))
        elif box == "sent" and r.id in acted and r.status != "Draft":
            out.append(summary(r, names))
        elif box == "all" and r.status != "Draft" and involved(db, a, r):
            out.append(summary(r, names))
    counts = {"inbox": sum(1 for r in rows if r.holder_id == uid and r.status in ("Pending", "Returned") and r.id not in trashed)}
    return ok({"box": box, "items": out, "counts": counts})


def detail(db, a: Access, nid) -> dict:
    r = ns_or_404(db, a, nid)
    if not involved(db, a, r):
        raise HTTPException(404, "NoteSheet not found")
    names = names_of(db, a.user.organization_id)
    uid = a.user.id
    holder, creator = r.holder_id == uid, r.created_by == uid
    project = None
    if r.project_id:
        pm = db.get(PmProject, r.project_id)
        pr = db.get(Project, r.project_id)
        project = f"{pm.business_no if pm else ''} · {pr.name if pr else ''}"
    fmt = db.get(PmNotesheetFormat, r.format_id) if r.format_id else None
    trashed = db.get(PmNotesheetTrash, (uid, nid))
    return {"id": r.id, "ref_no": r.ref_no, "format_id": r.format_id, "subject": r.subject, "body": r.body, "project_id": r.project_id,
            "status": r.status, "created_by": r.created_by, "holder_id": r.holder_id, "created_at": iso(r.created_at), "updated_at": iso(r.updated_at),
            "created_by_name": names.get(r.created_by), "holder_name": names.get(r.holder_id), "project": project, "format": fmt.name if fmt else None,
            "history": [{"id": x.id, "at": iso(x.at), "action": x.action, "comment": x.comment, "from": names.get(x.from_id), "to": names.get(x.to_id)}
                        for x in db.scalars(select(PmNotesheetAction).where(PmNotesheetAction.notesheet_id == nid).order_by(PmNotesheetAction.at))],
            "can": {"edit": creator and r.status in ("Draft", "Returned") and a.has(R.code("notesheet", "edit")),
                    "send": creator and r.status in ("Draft", "Returned") and a.has(R.code("notesheet", "create")),
                    "forward": holder and r.status == "Pending",
                    "approve": holder and r.status == "Pending" and a.has(R.code("notesheet", "approve")),
                    "reject": holder and r.status == "Pending" and a.has(R.code("notesheet", "approve")),
                    "send_back": holder and r.status == "Pending",
                    "comment": involved(db, a, r) and r.status not in ("Draft", "Closed"),
                    "close": creator and r.status in ("Approved", "Rejected"),
                    "trash": not trashed and r.status != "Draft" and not (holder and r.status in ("Pending", "Returned")),
                    "restore": bool(trashed) and not trashed.purged,
                    "delete": (creator and r.status == "Draft") or (a.admin and r.status == "Closed")}}


@router.get("/notesheets/{nid}")
def notesheet(nid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("notesheet", "view")
    return ok(detail(db, a, nid))


def check_project(db, a: Access, project_id):
    if project_id:
        get_pair(db, a, project_id)


@router.post("/notesheets", status_code=201)
def compose(body: NoteSheetIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("notesheet", "create")
    check_project(db, a, body.project_id)
    org = a.user.organization_id
    fy = R.fy_long(a.today)
    seq = (db.scalar(select(func.count()).select_from(PmNotesheet).where(PmNotesheet.organization_id == org, PmNotesheet.ref_no.like(f"NS/{fy}/%"))) or 0) + 1
    while db.scalar(select(PmNotesheet.id).where(PmNotesheet.organization_id == org, PmNotesheet.ref_no == f"NS/{fy}/{seq:04d}")):
        seq += 1
    ns = PmNotesheet(organization_id=org, ref_no=f"NS/{fy}/{seq:04d}", format_id=body.format_id, subject=body.subject.strip(), body=body.body,
                     project_id=body.project_id, created_by=a.user.id, status="Draft", holder_id=a.user.id, created_at=now(), updated_at=now())
    db.add(ns)
    db.flush()
    log(db, a, ns, "Created")
    db.flush()
    audit(db, request, a.user, "monitoring.notesheet_created", ns, new={"ref_no": ns.ref_no, "subject": ns.subject})
    return ok(detail(db, a, ns.id), "Draft saved")


@router.put("/notesheets/{nid}")
def edit(nid: str, body: NoteSheetIn, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    r = ns_or_404(db, a, nid)
    a.need("notesheet", "edit")
    if r.created_by != a.user.id or r.status not in ("Draft", "Returned"):
        raise HTTPException(403, "Only the originator can edit a draft or returned NoteSheet")
    check_project(db, a, body.project_id)
    r.subject, r.body, r.project_id, r.format_id, r.updated_at = body.subject.strip(), body.body, body.project_id, body.format_id, now()
    db.flush()
    return ok(detail(db, a, nid), "Draft saved")


@router.post("/notesheets/{nid}/send")
def send(nid: str, body: SendIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    r = ns_or_404(db, a, nid)
    a.need("notesheet", "create")
    if r.created_by != a.user.id or r.status not in ("Draft", "Returned"):
        raise HTTPException(403, "Only the originator can send a draft or returned NoteSheet")
    to = target_user(db, a, body.to_user)
    action = "Sent" if r.status == "Draft" else "Re-submitted"
    r.status, r.holder_id = "Pending", to.id
    log(db, a, r, action, to.id, body.comment)
    db.flush()
    audit(db, request, a.user, "monitoring.notesheet_sent", r, new={"ref_no": r.ref_no, "to": to.full_name})
    return ok(detail(db, a, nid), "NoteSheet sent")


@router.post("/notesheets/{nid}/act")
def act(nid: str, body: ActIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    r = ns_or_404(db, a, nid)
    a.need("notesheet", "view")
    if body.action == "comment":
        if not involved(db, a, r) or not body.comment.strip():
            raise HTTPException(422, "Write a comment")
        log(db, a, r, "Commented", None, body.comment)
        db.flush()
        return ok(detail(db, a, nid), "Comment added")
    if r.holder_id != a.user.id or r.status != "Pending":
        raise HTTPException(403, "This NoteSheet is not awaiting your action")
    if body.action in ("approve", "reject"):
        a.need("notesheet", "approve")
    if body.action in ("reject", "send_back") and not body.comment.strip():
        raise HTTPException(422, "A remark is required")
    if body.action == "forward":
        to = target_user(db, a, body.to_user)
        r.holder_id = to.id
        log(db, a, r, "Forwarded", to.id, body.comment)
        done = "NoteSheet forwarded"
    elif body.action == "approve":
        r.status, r.holder_id = "Approved", r.created_by
        log(db, a, r, "Approved", r.created_by, body.comment)
        done = "NoteSheet approved"
    elif body.action == "reject":
        r.status, r.holder_id = "Rejected", r.created_by
        log(db, a, r, "Rejected", r.created_by, body.comment)
        done = "NoteSheet rejected"
    else:  # send back to whoever passed it to me; to the originator it becomes "Returned"
        prev = db.scalar(select(PmNotesheetAction.from_id).where(PmNotesheetAction.notesheet_id == nid, PmNotesheetAction.to_id == a.user.id,
                                                                  PmNotesheetAction.action.in_(("Sent", "Re-submitted", "Forwarded")))
                         .order_by(PmNotesheetAction.at.desc()).limit(1))
        back_to = prev or r.created_by
        r.status, r.holder_id = ("Returned" if back_to == r.created_by else "Pending"), back_to
        log(db, a, r, "Sent back", back_to, body.comment)
        done = "NoteSheet sent back"
    db.flush()
    audit(db, request, a.user, f"monitoring.notesheet_{body.action}", r, new={"ref_no": r.ref_no, "comment": body.comment.strip()})
    return ok(detail(db, a, nid), done)


@router.post("/notesheets/{nid}/close")
def close(nid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    r = ns_or_404(db, a, nid)
    if r.created_by != a.user.id or r.status not in ("Approved", "Rejected"):
        raise HTTPException(403, "Only the originator can close an approved or rejected NoteSheet")
    r.status, r.holder_id = "Closed", None
    log(db, a, r, "Closed")
    db.flush()
    return ok(detail(db, a, nid), "NoteSheet closed")


@router.post("/notesheets/{nid}/trash")
def trash(nid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    r = ns_or_404(db, a, nid)
    if not involved(db, a, r):
        raise HTTPException(404, "NoteSheet not found")
    if r.status == "Draft":
        raise HTTPException(400, "Delete drafts instead of moving them to trash")
    if r.holder_id == a.user.id and r.status in ("Pending", "Returned"):
        raise HTTPException(400, "An item awaiting your action cannot be moved to trash")
    t = db.get(PmNotesheetTrash, (a.user.id, nid)) or PmNotesheetTrash(user_id=a.user.id, notesheet_id=nid)
    db.add(t)
    t.trashed_at, t.purged = now(), False
    db.flush()
    return ok({"ok": True}, "Moved to trash")


@router.post("/notesheets/{nid}/restore")
def restore(nid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    t = db.get(PmNotesheetTrash, (a.user.id, nid))
    if not t or t.purged:
        raise HTTPException(400, "Not in your trash (or already purged by the retention rule)")
    db.delete(t)
    db.flush()
    return ok({"ok": True}, "Restored")


@router.delete("/notesheets/{nid}")
def delete(nid: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    r = ns_or_404(db, a, nid)
    if not ((r.created_by == a.user.id and r.status == "Draft") or (a.admin and a.has(R.code("notesheet", "delete")) and r.status == "Closed")):
        raise HTTPException(403, "Only drafts (by their originator) or closed NoteSheets (by an administrator) can be deleted")
    old = {"ref_no": r.ref_no, "subject": r.subject}
    db.delete(r)
    db.flush()
    audit(db, request, a.user, "monitoring.notesheet_deleted", db.get(Organization, a.user.organization_id), old=old)
    return ok({"ok": True}, "Deleted")


# ------------------------------------------------------------------ admin: NoteSheet formats
class FormatIn(Input):
    id: str | None = None
    name: str = Field(min_length=2, max_length=120)
    template: str = Field(default="", max_length=20000)
    active: bool = True


@router.get("/notesheet-formats")
def all_formats(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "view")
    ensure_formats(db, a.user.organization_id)
    return ok([{"id": f.id, "name": f.name, "template": f.template, "active": f.active} for f in db.scalars(
        select(PmNotesheetFormat).where(PmNotesheetFormat.organization_id == a.user.organization_id).order_by(PmNotesheetFormat.name))])


@router.put("/notesheet-formats")
def save_format(body: FormatIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("admin", "edit")
    f = db.get(PmNotesheetFormat, body.id) if body.id else None
    if body.id and (not f or f.organization_id != a.user.organization_id):
        raise HTTPException(404, "Format not found")
    if not f:
        f = PmNotesheetFormat(organization_id=a.user.organization_id)
        db.add(f)
    f.name, f.template, f.active = body.name.strip(), body.template, body.active
    db.flush()
    audit(db, request, a.user, "monitoring.notesheet_format_saved", f, new=body.model_dump())
    return all_formats(a, db)


# ------------------------------------------------------------------ Contacts
class ContactIn(Input):
    name: str = Field(min_length=2, max_length=80)
    designation: str = Field(default="", max_length=120)
    dept: str = Field(default="", max_length=120)
    organisation: str = Field(default="", max_length=160)
    phone: str = Field(default="", max_length=40)
    mobile: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=160)
    category: str = Field(default="Internal", max_length=30)
    remarks: str = Field(default="", max_length=2000)


def contact_json(c: PmContact) -> dict:
    return {k: getattr(c, k) for k in ("id", "name", "designation", "dept", "organisation", "phone", "mobile", "email", "category", "remarks")}


@router.get("/contacts")
def contacts(q: str = Query("", max_length=100), a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("contacts", "view")
    rows = [contact_json(c) for c in db.scalars(select(PmContact).where(PmContact.organization_id == a.user.organization_id)
                                                  .order_by(PmContact.category, PmContact.name))]
    if q.strip():
        t = q.strip().lower()
        rows = [r for r in rows if t in " ".join(str(v) for v in r.values()).lower()]
    return ok({"contacts": rows, "can": {"create": a.has(R.code("contacts", "create")), "edit": a.has(R.code("contacts", "edit")),
                                         "delete": a.has(R.code("contacts", "delete"))}})


def own_contact(db, a: Access, cid) -> PmContact:
    c = db.get(PmContact, cid)
    if not c or c.organization_id != a.user.organization_id:
        raise HTTPException(404, "Contact not found")
    return c


@router.post("/contacts", status_code=201)
def add_contact(body: ContactIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("contacts", "create")
    c = PmContact(organization_id=a.user.organization_id, **{k: v.strip() for k, v in body.model_dump().items()})
    db.add(c)
    db.flush()
    audit(db, request, a.user, "monitoring.contact_added", c, new=contact_json(c))
    r = contacts("", a, db)
    r["message"] = "Contact saved"
    return r


@router.put("/contacts/{cid}")
def edit_contact(cid: str, body: ContactIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("contacts", "edit")
    c = own_contact(db, a, cid)
    old = contact_json(c)
    for k, v in body.model_dump().items():
        setattr(c, k, v.strip())
    db.flush()
    audit(db, request, a.user, "monitoring.contact_updated", c, old=old, new=contact_json(c))
    r = contacts("", a, db)
    r["message"] = "Contact saved"
    return r


@router.delete("/contacts/{cid}")
def delete_contact(cid: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("contacts", "delete")
    c = own_contact(db, a, cid)
    old = contact_json(c)
    db.delete(c)
    db.flush()
    audit(db, request, a.user, "monitoring.contact_removed", db.get(Organization, a.user.organization_id), old=old)
    r = contacts("", a, db)
    r["message"] = "Contact removed"
    return r


# ------------------------------------------------------------------ notification bell
def last_working_day(d):
    d -= timedelta(days=1)
    while d.weekday() == 6:  # Sunday off
        d -= timedelta(days=1)
    return d


@router.get("/notifications")
def notifications(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    items: list[dict] = []
    uid = a.user.id

    def add(kind, priority, title, detail_, route, at=None):
        items.append({"id": f"{kind}:{route}", "kind": kind, "priority": priority, "title": title, "detail": detail_, "at": at, "route": route})

    if a.has(R.code("notesheet", "view")):
        trashed = set(db.scalars(select(PmNotesheetTrash.notesheet_id).where(PmNotesheetTrash.user_id == uid)))
        for r in db.scalars(select(PmNotesheet).where(PmNotesheet.organization_id == a.user.organization_id, PmNotesheet.holder_id == uid,
                                                       PmNotesheet.status.in_(("Pending", "Returned"))).order_by(PmNotesheet.updated_at.desc())):
            if r.id not in trashed:
                add("notesheet", 1, f"NoteSheet {r.ref_no} {'returned to you' if r.status == 'Returned' else 'awaiting your action'}",
                    r.subject, f"/monitoring/notesheet?box=inbox&id={r.id}", iso(r.updated_at))
    pairs = pairs_for(db, a)
    ctx = build_ctx(db, a, pairs)
    fy = R.fy_short(a.today)
    ap = active_plan_ids(db, fy, [p.id for p, _ in pairs])
    lwd = last_working_day(a.today)
    month = a.today.strftime("%Y-%m")
    for p, m in pairs:
        if m.dropped:
            continue
        s = serialize(a, p, m, ctx)
        na = s["nextAction"]
        if na and na["allowed"] and not na["pending"] and R.FORMULATION <= m.stage <= R.STAGE2:
            add("clearance", 1 if m.stage in (R.STAGE1, R.STAGE2) else 2, f"{s['stageName']} ready for clearance", f"{s['code']} · {p.name}",
                f"/monitoring/details?id={p.id}")
        if m.stage != R.ONGOING or not a.manages(p.id):
            continue
        if s["category"] == "Corporate AMR" and a.has(R.code("scurve", "create")) and p.id not in ap:
            add("scurve", 2, "Publish S-Curve plan", f"{s['code']} · {p.name} has no active plan for FY {fy}", f"/monitoring/scurve?id={p.id}")
        if p.id in ap and a.has(R.code("dpr", "create")):
            if not db.scalar(select(PmDprEntry.id).where(PmDprEntry.project_id == p.id, PmDprEntry.on_date >= lwd).limit(1)):
                add("dpr", 2, f"DPR pending for {lwd:%d %b}", f"{s['code']} · {p.name}", f"/monitoring/dpr?id={p.id}")
        if s["category"] == "Plant Level AMR" and a.has(R.code("plant_amr_scheme", "edit")):
            if not db.get(PmPlantAmrMonthly, (p.id, month)):
                add("plant", 3, "Plant AMR monthly data due", f"{s['code']} · {p.name} – {a.today:%b %Y}", f"/monitoring/plant-scheme?id={p.id}")
        if s["status"] == "Expected Finish Missing":
            add("expected", 3, "Expected completion missing", f"{s['code']} · {p.name}", f"/monitoring/details?id={p.id}")
    if a.has(R.code("capex", "approve")):
        for r in db.scalars(select(PmCapexPlan).where(PmCapexPlan.organization_id == a.user.organization_id, PmCapexPlan.status == "draft")
                            .order_by(PmCapexPlan.created_at.desc())):
            add("capex", 2, "CAPEX plan awaiting approval", f"{r.name} (by {r.created_by})", f"/monitoring/capex?tab=approval&fy={r.fy}", iso(r.created_at))
    items.sort(key=lambda x: (x["priority"], x["title"]))
    return ok({"count": len(items), "items": items[:60]})
