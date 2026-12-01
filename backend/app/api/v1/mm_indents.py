"""Project MM → Summary Indent Progress (the user's "Summary Indent Progress MM Projects" sheet, 2026-11-19).

* Same columns as the sheet; "Pending > 3 months" / "Pending > 6 months" are calculated from the NIT date
  (as the sheet's formulas do) while the A/T is not issued.
* Last column: the latest 6 updates with date-time stamps. Older updates stay in the append-only history;
  Admin pulls them back on demand.
* Visibility is the A/T Register's: own register, everyone below in the organisation chart (view), leave
  nominations, and "all" for Admin / Department Head. Rights are the A/T Register rights (mm.atr.*).
* Dates can hold several values (date_log); Present status / Remarks entries start with date and time.
* Excel: download in the sheet's format; upload of the sheet with a preview (new rows only, duplicates skipped).
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select, func
from app.services.department_directory import department_choices
from app.api.v1.auth import ok
from app.api.v1.mm import MmAccess, mm_access, user_names, local_stamp, stamp_text, now, DateNote, ArchiveIn
from app.db.session import get_db
from app.models import MmIndent, MmIndentHistory, Organization, User
from app.schemas.foundation import Input
from app.services import performance
from app.services.audit import record as audit

router = APIRouter(prefix="/mm/indents", tags=["Project MM – Summary Indent Progress"])
DATES = ["received_date", "nit_date", "sch_tod", "act_tod", "price_bid_date", "bid_validity_date", "at_date"]
FIELDS = [  # (key, label) in the sheet's order
    ("description", "Description"), ("indenting_department", "Indenting Dept"), ("do", "DO"), ("indent_no", "Indent No. / PR No."),
    ("received_date", "Received Date"), ("estimate", "Estimate (LCNITC)"), ("nit_date", "NIT Date"), ("sch_tod", "Sch-TOD"),
    ("act_tod", "Act-TOD"), ("price_bid_date", "RA / Price bid opening Date"), ("bid_validity_date", "Bid validity date"),
    ("at_date", "A/T Date"), ("order_value", "Order Value (net of ITC) INR"), ("agency", "Name of the Agency"),
    ("remarks", "Present status / Remarks"),
]
LABEL = dict(FIELDS) | {"dealing_officer_id": "DO", "estimate_note": "Estimate note"}
EDITABLE = ["description", "indenting_department", "dealing_officer_id", "indent_no", "received_date", "estimate", "estimate_note",
            *[d for d in DATES if d != "received_date"], "order_value", "agency", "remarks"]
SHOWN_UPDATES = 6


def pending(r: MmIndent, today: date) -> tuple[int | None, str]:
    """Days since NIT while the A/T is not issued: 90–180 → "> 3 months", over 180 → "> 6 months"."""
    if not r.nit_date or r.at_date or r.status != "Active":
        return None, ""
    days = (today - r.nit_date).days
    return days, ("> 6 months" if days > 180 else "> 3 months" if days >= 90 else "")


def summary(h: MmIndentHistory) -> str:
    if h.action != "Updated":
        return h.action + (f": {h.remark}" if h.remark else "")
    parts = []
    for k, (old, new) in (h.changes or {}).items():
        label = LABEL.get(k, k.replace("_", " "))
        if k == "remarks":
            added = (new or "")[len(old or ""):].strip() if (new or "").startswith(old or "") else (new or "")
            parts.append(f"Remarks: {added[:120]}{'…' if len(added) > 120 else ''}")
        else:
            parts.append(f"{label}: {old if old not in (None, '') else '—'} → {new if new not in (None, '') else '—'}")
    return "; ".join(parts) + (f" ({h.remark})" if h.remark else "")


def hist_json(h: MmIndentHistory) -> dict:
    return {"at": h.at.isoformat(), "by": h.by_name, "action": h.action, "summary": summary(h)}


def updates_for(db, ids) -> tuple[dict, dict]:
    """Latest SHOWN_UPDATES updates per record and the total count."""
    latest: dict[str, list] = {}
    counts: dict[str, int] = dict(db.execute(select(MmIndentHistory.record_id, func.count()).where(MmIndentHistory.record_id.in_(ids or [""]))
                                             .group_by(MmIndentHistory.record_id)).all())
    rank = func.row_number().over(partition_by=MmIndentHistory.record_id, order_by=MmIndentHistory.at.desc()).label("rn")
    sub = select(MmIndentHistory, rank).where(MmIndentHistory.record_id.in_(ids or [""])).subquery()
    from sqlalchemy.orm import aliased
    H = aliased(MmIndentHistory, sub)
    for h in db.scalars(select(H).where(sub.c.rn <= SHOWN_UPDATES).order_by(sub.c.record_id, sub.c.at.desc())):
        latest.setdefault(h.record_id, []).append(hist_json(h))
    return latest, counts


def row_json(r: MmIndent, a: MmAccess, names: dict, today: date, ups: list, count: int) -> dict:
    days, bucket = pending(r, today)
    d = {k: getattr(r, k) for k in ["description", "indenting_department", "indent_no", "agency", "remarks", "estimate_note", "do_code", *DATES]}
    for k in DATES:
        d[k] = d[k].isoformat() if d[k] else None
    d.update({"id": r.id, "sl_no": r.sl_no, "estimate": float(r.estimate) if r.estimate is not None else None,
              "order_value": float(r.order_value) if r.order_value is not None else None,
              "dealing_officer_id": r.dealing_officer_id, "do": names.get(r.dealing_officer_id) or r.do_code or None,
              "date_log": r.date_log or {}, "raw": r.raw or {}, "status": r.status, "archive_reason": r.archive_reason, "version": r.version,
              "pending_days": days, "pending": bucket, "updates": ups, "updates_total": count, "hidden_updates": max(0, count - len(ups)),
              "last_change": r.updated_at.isoformat() if r.updated_at else None, "last_change_by": names.get(r.updated_by),
              "can_edit": a.can_edit(r), "can_archive": a.has("mm.atr.archive"),
              "acting_for": names.get(a.acting_for(r)) if a.acting_for(r) else None,
              "access": "own" if (r.dealing_officer_id == a.id or r.created_by == a.id) else "nominated" if r.dealing_officer_id in a.delegated_from
                        else "all" if a.all else "team"})
    return d


def need_view(a: MmAccess):
    if not (a.has("mm.atr.view") or a.in_department or a.delegated_from or a.team_records):
        raise HTTPException(403, "Your role cannot view the Summary Indent Progress")


def own(db, a: MmAccess, rid) -> MmIndent:
    r = db.scalar(select(MmIndent).where(MmIndent.id == rid, a.visible(MmIndent)))
    if not r:
        raise HTTPException(404, "Indent not found")
    return r


def add_history(db, a: MmAccess, r: MmIndent, action: str, changes: dict | None = None, remark: str = ""):
    db.add(MmIndentHistory(record_id=r.id, at=now(), by_id=a.id, by_name=a.name, action=action, changes=changes or {}, remark=remark))


# ------------------------------------------------------------------ list / detail
@router.get("")
def listing(archived: bool = False, q: str | None = Query(None, max_length=100), do: str | None = None, dept: str | None = None,
            bucket: Literal["", "3", "6", "open", "issued"] = "", a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    need_view(a)
    if archived and not a.has("mm.atr.archive"):
        raise HTTPException(403, "Only users who can archive records can see the archive")
    query = select(MmIndent).where(a.visible(MmIndent), MmIndent.status == ("Archived" if archived else "Active"))
    if do:
        query = query.where(MmIndent.dealing_officer_id == do)
    if dept:
        query = query.where(MmIndent.indenting_department == dept)
    if q:
        t = f"%{q.strip()}%"
        query = query.where(MmIndent.description.ilike(t) | MmIndent.indent_no.ilike(t) | MmIndent.agency.ilike(t) | MmIndent.remarks.ilike(t))
    rows = list(db.scalars(query.order_by(MmIndent.sl_no)))
    names = user_names(db, a.org)
    ups, counts = updates_for(db, [r.id for r in rows])
    out = [row_json(r, a, names, a.today, ups.get(r.id, []), counts.get(r.id, 0)) for r in rows]
    if bucket == "3":
        out = [x for x in out if x["pending"] == "> 3 months"]
    elif bucket == "6":
        out = [x for x in out if x["pending"] == "> 6 months"]
    elif bucket == "open":
        out = [x for x in out if not x["at_date"]]
    elif bucket == "issued":
        out = [x for x in out if x["at_date"]]
    officers = sorted({(x["dealing_officer_id"], x["do"]) for x in out if x["dealing_officer_id"]}, key=lambda t: t[1] or "")
    unmapped = sorted(set(db.scalars(select(MmIndent.do_code).where(MmIndent.organization_id == a.org, MmIndent.dealing_officer_id.is_(None),
                                                                    MmIndent.do_code.is_not(None))))) if a.admin else []
    return ok({"rows": out, "unmappedCodes": unmapped, "officers": [{"id": i, "name": n} for i, n in officers],
               "departments": list(dict.fromkeys(row["name"] for row in department_choices(db, a.org))),
               "canCreate": a.has("mm.atr.create"), "admin": a.admin, "shown": SHOWN_UPDATES})


@router.get("/{rid}/history")
def history(rid: str, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Latest 6 updates for everyone who sees the row; Admin pulls back the complete history."""
    r = own(db, a, rid)
    q = select(MmIndentHistory).where(MmIndentHistory.record_id == r.id).order_by(MmIndentHistory.at.desc())
    if not a.admin:
        q = q.limit(SHOWN_UPDATES)
    return ok({"items": [hist_json(h) | {"changes": h.changes, "remark": h.remark} for h in db.scalars(q)], "complete": a.admin})


# ------------------------------------------------------------------ create / update
class IndentIn(Input):
    description: str = Field(min_length=3, max_length=8000)
    indenting_department: str = Field(default="", max_length=160)
    dealing_officer_id: str | None = None
    indent_no: str = Field(default="", max_length=80)
    received_date: date | None = None
    estimate: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    estimate_note: str | None = Field(default=None, max_length=60)
    nit_date: date | None = None
    sch_tod: date | None = None
    act_tod: date | None = None
    price_bid_date: date | None = None
    bid_validity_date: date | None = None
    at_date: date | None = None
    order_value: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    agency: str | None = Field(default=None, max_length=200)
    remarks: str | None = Field(default=None, max_length=20000)
    extra_dates: dict[Literal["received_date", "nit_date", "sch_tod", "act_tod", "price_bid_date", "bid_validity_date", "at_date"], list[DateNote]] | None = None
    version: int | None = None


def norm(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    return v


def apply(r: MmIndent, body: IndentIn) -> dict:
    changes = {}
    for k in EDITABLE:
        v = getattr(body, k)
        if isinstance(v, str):
            v = v.strip() or (None if k not in ("indenting_department", "indent_no", "description") else "")
        old = getattr(r, k)
        if norm(old) != norm(v):
            changes[k] = [norm(old), norm(v)]
            setattr(r, k, v)
    return changes


def log_dates(r: MmIndent, a: MmAccess, changes: dict, extra: dict | None):
    log = {k: list(v) for k, v in (r.date_log or {}).items()}
    when = now().isoformat()
    for k in DATES:
        if k in changes and changes[k][0]:
            log.setdefault(k, []).append({"date": changes[k][0], "note": "Earlier date (revised)", "at": when, "by": a.name})
    for k, items in (extra or {}).items():
        for it in items:
            log.setdefault(k, []).append({"date": it.date.isoformat(), "note": it.note.strip(), "at": when, "by": a.name})
            changes.setdefault(f"{LABEL.get(k, k)} (additional date)", [None, f"{it.date.isoformat()} {it.note.strip()}".strip()])
    r.date_log = log


def check_officer(db, a: MmAccess, officer_id):
    if officer_id:
        u = db.get(User, officer_id)
        if not u or u.organization_id != a.org or not u.is_active:
            raise HTTPException(422, "Choose an active user as Dealing Officer")


@router.post("", status_code=201)
def create(body: IndentIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.has("mm.atr.create"):
        raise HTTPException(403, "Your role cannot add indents")
    performance.lock(db, a.user)
    check_officer(db, a, body.dealing_officer_id)
    body.remarks = stamp_text(None, body.remarks, local_stamp(db, a))
    sl = (db.scalar(select(func.max(MmIndent.sl_no)).where(MmIndent.organization_id == a.org)) or 0) + 1
    r = MmIndent(organization_id=a.org, sl_no=sl, description="", indenting_department="", indent_no="", status="Active",
                 created_by=a.id, updated_by=a.id, created_at=now(), updated_at=now(), version=1)
    for k in EDITABLE:
        if k not in ("description", "indenting_department", "indent_no"):
            setattr(r, k, None)
    changes = apply(r, body)
    if not r.dealing_officer_id and a.has("mm.atr.edit"):
        r.dealing_officer_id = a.id
    log_dates(r, a, changes, body.extra_dates)
    db.add(r)
    db.flush()
    add_history(db, a, r, "Created")
    audit(db, request, a.user, "mm.indent_created", r, new={"sl_no": sl, "indent_no": r.indent_no})
    return ok({"id": r.id}, f"Indent Sl. No. {sl} added")


@router.put("/{rid}")
def update(rid: str, body: IndentIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    r = own(db, a, rid)
    if not a.can_edit(r):
        raise HTTPException(403, "You can update only active indents assigned to you")
    if body.version is not None and body.version != r.version:
        raise HTTPException(409, "This indent changed meanwhile. Refresh before editing")
    if body.dealing_officer_id != r.dealing_officer_id:
        if not (a.admin or (a.all and a.has("mm.atr.edit")) or r.created_by == a.id):
            raise HTTPException(403, "Only the Department Head, an administrator or the creator can reassign the Dealing Officer")
        check_officer(db, a, body.dealing_officer_id)
    body.remarks = stamp_text(r.remarks, body.remarks, local_stamp(db, a))
    changes = apply(r, body)
    log_dates(r, a, changes, body.extra_dates)
    if not changes:
        raise HTTPException(422, "No changes to save")
    if "dealing_officer_id" in changes:  # names, not ids, in the update log
        names = user_names(db, a.org)
        changes["dealing_officer_id"] = [names.get(x, x) for x in changes["dealing_officer_id"]]
    r.updated_at, r.updated_by, r.version = now(), a.id, r.version + 1
    officer_for = a.acting_for(r)
    add_history(db, a, r, "Updated", changes, f"on behalf of {user_names(db, a.org).get(officer_for)} (leave nomination)" if officer_for else "")
    db.flush()
    audit(db, request, a.user, "mm.indent_updated", r, new={"sl_no": r.sl_no, "fields": sorted(changes)})
    return ok({"id": r.id}, f"Sl. No. {r.sl_no} saved")


@router.post("/{rid}/archive")
def archive(rid: str, body: ArchiveIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    if not a.has("mm.atr.archive"):
        raise HTTPException(403, "Your role cannot archive indents")
    r = own(db, a, rid)
    restore = r.status == "Archived"
    r.status, r.archive_reason = ("Active", None) if restore else ("Archived", body.reason.strip())
    r.updated_at, r.updated_by, r.version = now(), a.id, r.version + 1
    add_history(db, a, r, "Restored" if restore else "Archived", {}, body.reason.strip())
    db.flush()
    audit(db, request, a.user, "mm.indent_restored" if restore else "mm.indent_archived", r, new={"sl_no": r.sl_no, "reason": body.reason.strip()})
    return ok({"id": r.id}, f"Sl. No. {r.sl_no} {'restored' if restore else 'archived'}")


# ------------------------------------------------------------------ Excel
HEADS = ["Sl. No.", "Description", "Indenting Dept", "DO", "Indent No./ PR No.", "Received Date", "Estimate (LCNITC)", "NIT Date",
         "Sch- TOD", "Act- TOD", "RA/Price bid opening Date", "Bid validity date", "A/T Date", "Order Value (net of ITC) INR",
         "Name of the Agency", "Present status/Remarks", "Pending > 3 months", "Pending > 6 months", "Last Updates (latest 6)"]


@router.get("/export")
def export(archived: bool = False, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    need_view(a)
    rows = list(db.scalars(select(MmIndent).where(a.visible(MmIndent), MmIndent.status == ("Archived" if archived else "Active")).order_by(MmIndent.sl_no)))
    names = user_names(db, a.org)
    ups, counts = updates_for(db, [r.id for r in rows])
    wb = Workbook()
    ws = wb.active
    ws.title = "All Cases"
    ws.append([f"Summary Indent Progress as on {a.today:%d.%m.%Y}"])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(HEADS))
    ws["A1"].font = Font(bold=True, size=13)
    ws.append(HEADS)
    for c in ws[2]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F2A4A"), Alignment(wrap_text=True, vertical="center")
    fmt = lambda d: d.strftime("%d.%m.%Y") if d else ""  # noqa: E731

    def dates(r, k):
        cur = fmt(getattr(r, k))
        more = [f"{datetime.fromisoformat(x['date']):%d.%m.%Y}{' (' + x['note'] + ')' if x.get('note') else ''}" for x in (r.date_log or {}).get(k, [])]
        raw = (r.raw or {}).get(k)
        return "\n".join([x for x in [cur, *more] if x] + ([str(raw)] if raw and not cur else []))
    for r in rows:
        days, bucket = pending(r, a.today)
        u = "\n".join(f"{datetime.fromisoformat(x['at']).astimezone():%d.%m.%Y %H:%M} {x['by']}: {x['summary']}" for x in ups.get(r.id, []))
        ws.append([r.sl_no, r.description, r.indenting_department, names.get(r.dealing_officer_id) or r.do_code or "", r.indent_no,
                   dates(r, "received_date"), float(r.estimate) if r.estimate is not None else (r.estimate_note or ""), dates(r, "nit_date"),
                   dates(r, "sch_tod"), dates(r, "act_tod"), dates(r, "price_bid_date"), dates(r, "bid_validity_date"), dates(r, "at_date"),
                   float(r.order_value) if r.order_value is not None else "", r.agency or "", r.remarks or "",
                   days if bucket == "> 3 months" else "-", days if bucket == "> 6 months" else "-", u])
    for col, w in zip("ABCDEFGHIJKLMNOPQRS", [7, 45, 16, 10, 18, 12, 14, 12, 12, 12, 14, 12, 12, 16, 24, 60, 10, 10, 60]):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=3):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "C3"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="Summary_Indent_Progress_{a.today:%d.%m.%Y}.xlsx"'})


DATE_RE = re.compile(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})")
HEAD_KEYS = {"sl": "sl", "description": "description", "indenting": "indenting_department", "do": "do", "indent": "indent_no",
             "received": "received_date", "estimate": "estimate", "nit": "nit_date", "sch": "sch_tod", "act": "act_tod",
             "ra/price": "price_bid_date", "price": "price_bid_date", "bid validity": "bid_validity_date", "a/t": "at_date",
             "order value": "order_value", "agency": "agency", "present status": "remarks", "remarks": "remarks"}


def head_key(text: str) -> str | None:
    t = " ".join(str(text or "").lower().replace("\n", " ").split())
    if not t:
        return None
    if t.startswith("sl"):
        return "sl"
    if t.startswith("pending"):
        return None
    for k in ("present status", "bid validity", "ra/price", "order value", "description", "indenting", "received", "estimate",
              "agency", "remarks", "indent", "nit", "sch", "act", "price", "a/t"):
        if t.startswith(k) or (k in ("ra/price", "bid validity", "order value", "present status") and k in t):
            return HEAD_KEYS[k]
    return "do" if t == "do" else None


def parse_dates(v) -> tuple[list[date], str | None]:
    """All dates in a cell (sheet cells hold dates, dd.mm.yyyy text, or two dates such as "05-11-2026 / 20-11-2026")."""
    if isinstance(v, datetime):
        return [v.date()], None
    if isinstance(v, date):
        return [v], None
    text = str(v or "").strip()
    out = []
    for d, m, y in DATE_RE.findall(text):
        y = int(y) + (2000 if len(y) == 2 else 0)
        try:
            out.append(date(y, int(m), int(d)))
        except ValueError:
            pass
    return out, (text if text and text not in ("-", "_", "—") and not out else None)


def initials(name: str) -> set[str]:
    parts = [p for p in re.split(r"[\s.]+", name.upper()) if p]
    return {"".join(p[0] for p in parts), (parts[0][0] + parts[-1][0]) if len(parts) > 1 else ""} - {""}


@router.post("/import")
async def import_sheet(request: Request, apply_: bool = Query(False, alias="apply"), a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Upload the Summary Indent Progress sheet. apply=false previews; apply=true adds the new rows. A row whose
    Indent No./PR No. already exists is skipped. DO initials are matched to users; unmatched ones are kept as text."""
    from openpyxl import load_workbook
    if not a.has("mm.atr.create"):
        raise HTTPException(403, "Your role cannot add indents")
    content = await request.body()
    if not content or len(content) > 15 * 1024 * 1024:
        raise HTTPException(422, "Upload the Summary Indent Progress workbook (.xlsx, up to 15 MB)")
    try:
        ws = load_workbook(io.BytesIO(content), data_only=True, read_only=True).worksheets[0]
        rows = list(ws.iter_rows(values_only=True))
    except Exception:
        raise HTTPException(422, "The file is not a readable Excel (.xlsx) workbook")
    hi = next((i for i, r in enumerate(rows[:15]) if r and any(str(c or "").strip().lower().startswith("description") for c in r)), None)
    if hi is None:
        raise HTTPException(422, "Header row not found: the sheet needs a 'Description' column like the Summary Indent Progress format")
    cols = {i: head_key(c) for i, c in enumerate(rows[hi])}
    users = list(db.scalars(select(User).where(User.organization_id == a.org, User.is_active.is_(True), User.is_super_admin.is_(False))))
    by_code: dict[str, list] = {}
    for u in users:
        for code in initials(u.full_name or ""):
            by_code.setdefault(code, []).append(u)
    dkey = lambda ind, desc: f"{(ind or '').strip().lower()}|{' '.join((desc or '').lower().split())}"  # noqa: E731
    existing = {dkey(i, d) for i, d in db.execute(select(MmIndent.indent_no, MmIndent.description).where(MmIndent.organization_id == a.org))}
    new, skipped, unmatched, notes, seen = [], [], set(), [], set()
    for n, r in enumerate(rows[hi + 1:], start=hi + 2):
        v = {cols[i]: c for i, c in enumerate(r) if cols.get(i)}
        desc = str(v.get("description") or "").strip()
        if not desc:
            continue
        ind = str(v.get("indent_no") or "").strip()
        key = dkey(ind, desc)
        if key in existing or key in seen:
            skipped.append(f"Row {n}: {ind or desc[:40]} is already in the register (same Indent / PR No. and description)")
            continue
        seen.add(key)
        item = {"description": desc[:8000], "indenting_department": str(v.get("indenting_department") or "").strip()[:160],
                "indent_no": ind[:80], "agency": (str(v.get("agency") or "").strip() or None), "remarks": (str(v.get("remarks") or "").strip() or None),
                "date_log": {}, "raw": {}}
        code = str(v.get("do") or "").strip().upper()
        match = by_code.get(code, [])
        item["do_code"], item["dealing_officer_id"] = code or None, (match[0].id if len(match) == 1 else None)
        if code and len(match) != 1:
            unmatched.add(code)
        for k in DATES:
            ds, raw = parse_dates(v.get(k))
            item[k] = ds[-1] if ds else None
            if len(ds) > 1:
                item["date_log"][k] = [{"date": d.isoformat(), "note": "From the uploaded sheet", "at": now().isoformat(), "by": a.name} for d in ds[:-1]]
            if raw:
                item["raw"][k] = raw[:200]
                notes.append(f"Row {n}: {LABEL.get(k, k)} '{raw[:40]}' kept as text")
        for k in ("estimate", "order_value"):
            x = v.get(k)
            try:
                item[k] = Decimal(str(x).replace(",", "").strip()) if x not in (None, "", "-", "_") else None
                if item[k] is not None and (not item[k].is_finite() or item[k] < 0):
                    raise InvalidOperation
            except (InvalidOperation, ValueError):
                item[k] = None
                if k == "estimate":
                    item["estimate_note"] = str(x).strip()[:60]
                else:
                    item["raw"][k] = str(x)[:200]
        new.append(item)
    result = {"new": len(new), "skipped": skipped[:200], "unmatched_do": sorted(unmatched), "notes": notes[:200],
              "preview": [{"description": x["description"][:80], "indent_no": x["indent_no"], "do": x["do_code"]} for x in new[:20]]}
    if not apply_:
        return ok(result, f"{len(new)} new indent(s) found" + (f", {len(skipped)} already in the register" if skipped else ""))
    performance.lock(db, a.user)
    sl = db.scalar(select(func.max(MmIndent.sl_no)).where(MmIndent.organization_id == a.org)) or 0
    for x in new:
        sl += 1
        r = MmIndent(organization_id=a.org, sl_no=sl, status="Active", created_by=a.id, updated_by=a.id, created_at=now(), updated_at=now(), version=1,
                     **{k: x.get(k) for k in ["description", "indenting_department", "indent_no", "agency", "remarks", "do_code", "dealing_officer_id",
                                               "estimate", "order_value", *DATES]},
                     estimate_note=x.get("estimate_note"), date_log=x["date_log"] or None, raw=x["raw"] or None)
        db.add(r)
        db.flush()
        add_history(db, a, r, "Imported", remark="Uploaded from the Summary Indent Progress sheet")
    db.flush()
    audit(db, request, a.user, "mm.indents_imported", db.get(Organization, a.org), new={"rows": len(new), "skipped": len(skipped)})
    return ok(result, f"{len(new)} indent(s) added to the register")


class CodeIn(Input):
    code: str = Field(min_length=1, max_length=20)
    user_id: str


@router.post("/assign-code")
def assign_code(body: CodeIn, request: Request, a: MmAccess = Depends(mm_access), db=Depends(get_db, scope="function")):
    """Admin: make a user the Dealing Officer of every indent carrying these DO initials (from the uploaded sheet)
    that has no Dealing Officer yet. Each row's history records the change."""
    if not a.admin:
        raise HTTPException(403, "Only Admin can map DO initials to users")
    check_officer(db, a, body.user_id)
    code = body.code.strip().upper()
    name = user_names(db, a.org).get(body.user_id)
    rows = list(db.scalars(select(MmIndent).where(MmIndent.organization_id == a.org, MmIndent.do_code == code, MmIndent.dealing_officer_id.is_(None))))
    for r in rows:
        r.dealing_officer_id, r.updated_at, r.updated_by, r.version = body.user_id, now(), a.id, r.version + 1
        add_history(db, a, r, "Updated", {"dealing_officer_id": [code, name]})
    db.flush()
    audit(db, request, a.user, "mm.indent_do_mapped", db.get(Organization, a.org), new={"code": code, "user": name, "rows": len(rows)})
    return ok({"rows": len(rows)}, f"{len(rows)} indent(s) with DO '{code}' now assigned to {name}")
