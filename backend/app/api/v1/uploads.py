"""Upload reconciliation API (2026-11-21): preview → row decisions → apply, with the upload history.

POST /performance/uploads/{module}/preview?filename=…[&cycle_id=…]   raw file body (xlsx / csv)
POST /performance/uploads/{id}/apply      {"decisions": [{"row": 5, "action": "accept|correct|reject|skip", "values": {...}}]}
POST /performance/uploads/{id}/cancel
GET  /performance/uploads?module=…         history (without rows)
GET  /performance/uploads/{id}             one upload with every row, decision and result
GET  /performance/uploads/{id}/report.xlsx the reconciliation as Excel"""
from __future__ import annotations

import io
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select

from app.api.v1.auth import ok
from app.api.v1.employee_import import uploaded_bytes
from app.core.permissions import current_user
from app.db.session import get_db
from app.models.project_kpa import UploadBatch
from app.schemas.foundation import Input
from app.services import upload_reconcile as svc

router = APIRouter(prefix="/performance/uploads", tags=["Upload reconciliation"])


def can_upload(db, user, module) -> bool:
    from app.api.v1 import kpa_targets
    from app.api.v1.home import is_admin
    if module == "kpa_library":  # same rule as the KPA Library download / upload: Admin only
        return bool(user.is_super_admin) or is_admin(user)
    if module == "target_sheet":
        return kpa_targets.can_edit(user)
    return False


def can_see(db, user, module) -> bool:
    from app.api.v1 import kpa_targets
    return can_upload(db, user, module) or (module == "target_sheet" and kpa_targets.can_view(user))


def _batch(db, user, key) -> UploadBatch:
    b = db.get(UploadBatch, key)
    if not b or b.organization_id != user.organization_id:
        raise HTTPException(404, "Upload not found")
    if not can_see(db, user, b.module):
        raise HTTPException(403, "You cannot open this upload")
    return b


@router.post("/{module}/preview")
async def preview(module: Literal["kpa_library", "target_sheet"], request: Request, filename: str = Query(max_length=255),
                  cycle_id: str | None = Query(default=None), user=Depends(current_user), db=Depends(get_db, scope="function")):
    if not can_upload(db, user, module):
        raise HTTPException(403, "Only Admin can upload the KPA Library" if module == "kpa_library" else "Your role cannot change KPA targets")
    if module == "target_sheet" and not cycle_id:
        raise HTTPException(422, "Choose the financial year")
    content = await uploaded_bytes(request)
    if not content:
        raise HTTPException(422, "The file is empty")
    b = svc.preview(db, request, user, module, filename, content, {"cycle_id": cycle_id} if cycle_id else None)
    c = b.counts
    msg = (f"{c.get('total', 0)} row(s) checked: {c.get('New', 0)} new, {c.get('Modified', 0)} modified, {c.get('Existing', 0)} unchanged, "
           f"{c.get('Duplicate', 0)} duplicate · {c.get('status_Error', 0)} error(s), {c.get('status_Conflict', 0)} conflict(s)")
    return ok(svc.batch_json(b), msg)


class DecisionIn(Input):
    row: int
    action: Literal["accept", "correct", "reject", "skip"]
    values: dict[str, str | float | int | None] | None = None
    choices: dict[str, Literal["old", "new"]] | None = None  # per column: keep the value in the system, or take the uploaded one


class ApplyIn(Input):
    decisions: list[DecisionIn] = Field(max_length=svc.MAX_ROWS)


@router.post("/{key}/apply")
def apply(key: str, body: ApplyIn, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    b = _batch(db, user, key)
    if not can_upload(db, user, b.module):
        raise HTTPException(403, "Your role cannot save this upload")
    result = svc.apply(db, request, user, b, [d.model_dump() for d in body.decisions])
    return ok(svc.batch_json(b), f"Saved {result.get('saved', 0)} record(s): {result['accepted']} accepted, {result['corrected']} corrected, "
                                 f"{result['rejected']} rejected, {result['skipped']} skipped")


@router.post("/{key}/cancel")
def cancel(key: str, request: Request, user=Depends(current_user), db=Depends(get_db, scope="function")):
    b = _batch(db, user, key)
    if not can_upload(db, user, b.module):
        raise HTTPException(403, "Your role cannot cancel this upload")
    svc.cancel(db, request, user, b)
    return ok(svc.batch_json(b, full=False), "Upload cancelled: nothing was saved")


@router.get("")
def history(module: str | None = None, user=Depends(current_user), db=Depends(get_db, scope="function")):
    q = select(UploadBatch).where(UploadBatch.organization_id == user.organization_id).order_by(UploadBatch.created_at.desc()).limit(300)
    if module:
        q = q.where(UploadBatch.module == module)
    return ok([svc.batch_json(b, full=False) for b in db.scalars(q) if can_see(db, user, b.module)])


@router.get("/{key}")
def detail(key: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    return ok(svc.batch_json(_batch(db, user, key)))


@router.get("/{key}/report.xlsx")
def report(key: str, user=Depends(current_user), db=Depends(get_db, scope="function")):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    b = _batch(db, user, key)
    decisions = {d["row"]: d["action"] for d in (b.decisions or [])}
    wb = Workbook()
    ws = wb.active
    ws.title = "Reconciliation"
    ws.append([f"{svc.MODULES.get(b.module, b.module)} upload", b.file_name, "Uploaded by", b.created_by_name,
               b.created_at.strftime("%d-%m-%Y %H:%M") if b.created_at else "", "Status", b.status])
    ws.append(["Row", "Key", "Record", "Validation", "Recommended", "Decision", "Column", "Existing value", "Uploaded value", "Different", "Issue"])
    for c in ws[2]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="173354")
    red, amber = PatternFill("solid", fgColor="FDE2E1"), PatternFill("solid", fgColor="FFF4CC")
    for r in b.rows or []:
        first = True
        for m in r.get("messages", []):
            ws.append([r["row"], r["key"], r["kind"], r["status"], r["recommended"], decisions.get(r["row"], ""), "(row)", "", "", "", m["text"]])
        for c in r["cells"]:
            if not (c["changed"] or c.get("issue")) and not first:
                continue
            first = False
            ws.append([r["row"], r["key"], r["kind"], r["status"], r["recommended"], decisions.get(r["row"], ""), c["column"],
                       c["existing"] or "", c["uploaded"] or "", "Yes" if c["changed"] else "", c.get("issue") or ""])
            if c.get("level") in ("error", "conflict"):
                for x in ws[ws.max_row]:
                    x.fill = red if c["level"] == "error" else amber
    for i, w in enumerate([7, 16, 11, 12, 13, 11, 22, 28, 28, 9, 60], start=1):
        ws.column_dimensions[ws.cell(row=2, column=i).column_letter].width = w
    ws.freeze_panes = "A3"
    buf = io.BytesIO()
    wb.save(buf)
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="upload-reconciliation-{b.id[:8]}.xlsx"'})
