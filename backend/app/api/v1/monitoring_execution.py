"""Project Monitoring, stage 2: Contract Details & Appendix-2, Billing Schedule, Corporate AMR
Master, Plant Level AMR Master and Scheme. Follows the draft's routers/contracts.py and
routers/execution.py. BE / RE / Actual columns of the AMR masters come with the CAPEX stage."""
from __future__ import annotations

from datetime import date, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select
from app.api.v1.auth import ok
from app.api.v1.monitoring import Access, access, build_ctx, get_pair, pairs_for, serialize, settings_of, iso
from app.db.session import get_db
from app.models import (
    PmAppendixActivity, PmBillingMilestone, PmContract, PmCorporateAmr, PmPlantAmr, PmPlantAmrMonthly, PmProgressLog, PmCapexActual,
)
from app.schemas.foundation import Input
from app.services.audit import record
from app.services import monitoring_rules as R

router = APIRouter(prefix="/monitoring", tags=["Project Monitoring – execution"])
D = lambda v: Decimal(str(v)) if v is not None else None  # noqa: E731
F = lambda v: float(v) if v is not None else None  # noqa: E731


from app.services.monitoring_progress import has_published_plan, active_plan_ids  # noqa: E402


# ------------------------------------------------------------------ contracts & Appendix-2
class ContractIn(Input):
    contract_no: str = Field(min_length=1, max_length=60)
    contractor: str = Field(default="", max_length=200)
    executing_agency: str = Field(default="", max_length=200)
    award_date: date | None = None
    value: float = Field(ge=0, default=0)
    start: date | None = None
    finish: date | None = None
    remarks: str = Field(default="", max_length=2000)


class AppendixRow(Input):
    id: str | None = None
    contract_id: str | None = None
    indent_level: int | None = Field(default=None, ge=0, le=5)
    grp: str = Field(default="", max_length=120)
    name: str = Field(min_length=1, max_length=160)
    uom: str = Field(default="", max_length=30)
    scope_qty: float = Field(ge=0)
    start_month: Decimal | None = Field(default=None, ge=0, le=1200, max_digits=7, decimal_places=3)
    finish_month: Decimal | None = Field(default=None, ge=0, le=1200, max_digits=7, decimal_places=3)
    weight: float = Field(ge=0, le=100)
    start: date | None = None
    finish: date | None = None


class AppendixIn(Input):
    month_origin: Literal[0, 1] | None = None
    rows: list[AppendixRow]


def contract_json(c: PmContract) -> dict:
    return {"id": c.id, "contract_no": c.contract_no, "contractor": c.contractor, "executing_agency": c.executing_agency,
            "award_date": iso(c.award_date), "value": F(c.value), "start": iso(c.start), "finish": iso(c.finish), "remarks": c.remarks}


def appendix_schedule_date(effective: date, month: Decimal, finish: bool = False, origin: int = 1) -> date:
    """Month 1 begins on the effective date; fractional months use that contract month's length."""
    from app.api.v1.project_contract import completion
    # Zero and one are both accepted for the contract's first month.  The
    # start value must never change the interpretation of any finish month.
    value = Decimal(str(month))
    if not value:
        return effective
    whole = int(value)
    fraction = value - whole
    offset = whole if finish and not fraction else whole - 1
    base = completion(effective, offset, "Month")
    following = completion(effective, offset + 1, "Month")
    days = int((fraction * (following - base).days).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return base + timedelta(days=days - (1 if finish else 0))


def appendix_hierarchy(rows: list[AppendixRow], effective: date | None, origin: int, *, choose_origin: bool = False, strict_dates: bool = True):
    """Return copied rows with parent bounds calculated from direct children, deepest first."""
    items = [row.model_copy(deep=True) for row in rows]
    children: list[list[int]] = [[] for _ in items]
    stack: list[int] = []
    for index, row in enumerate(items):
        level = row.indent_level or 0
        if (index == 0 and level != 0) or (index > 0 and level > (items[index - 1].indent_level or 0) + 1):
            raise HTTPException(422, f"Row {index + 1}: an indented activity must follow its parent")
        while stack and (items[stack[-1]].indent_level or 0) >= level:
            stack.pop()
        if level and not stack:
            raise HTTPException(422, f"Row {index + 1}: parent activity is missing")
        if stack:
            children[stack[-1]].append(index)
        stack.append(index)
    # Derive months first so a top-level parent can establish zero/one numbering.
    for index in reversed(range(len(items))):
        if not children[index]:
            continue
        subs = [items[i] for i in children[index]]
        child_starts = [r.start for r in subs if r.start is not None]
        child_ends = [r.finish for r in subs if r.finish is not None]
        items[index].start = min(child_starts) if child_starts else None
        items[index].finish = max(child_ends) if child_ends else None
        starts = [r.start_month for r in subs if r.start_month is not None]
        ends = [r.finish_month for r in subs if r.finish_month is not None]
        items[index].start_month = min(starts) if starts and not any(r.start and r.start_month is None for r in subs) else None
        items[index].finish_month = max(ends) if ends and not any(r.finish and r.finish_month is None for r in subs) else None
    # Keep the legacy argument and stored field for compatibility, but use one
    # consistent numbering scheme regardless of the first activity's input.
    origin = 1
    for index in reversed(range(len(items))):
        row = items[index]
        if children[index]:
            subs = [items[i] for i in children[index]]
            starts = [r.start for r in subs if r.start is not None]
            ends = [r.finish for r in subs if r.finish is not None]
            row.start, row.finish = (min(starts) if starts else None), (max(ends) if ends else None)
        else:
            if strict_dates and (row.start_month is not None or row.finish_month is not None) and not effective:
                raise HTTPException(422, "Set the contract effective date in Project MM first")
            if row.start_month is not None and row.finish_month is not None and row.finish_month < row.start_month:
                raise HTTPException(422, f"Row {index + 1}: finish month must not be before start month")
            if row.start_month is not None and effective:
                row.start = appendix_schedule_date(effective, row.start_month, origin=origin)
            if row.finish_month is not None and effective:
                row.finish = appendix_schedule_date(effective, row.finish_month, True, origin)
        if row.start and row.finish and row.finish < row.start:
            raise HTTPException(422, f"Row {index + 1} ({row.name}): finish is before start")
    return items, origin, children


def appendix_model_rows(records):
    return [AppendixRow(id=r.id, contract_id=r.contract_id, indent_level=r.indent_level, grp=r.grp, name=r.name,
                        uom=r.uom, scope_qty=F(r.scope_qty) or 0, weight=F(r.weight) or 0,
                        start_month=r.start_month, finish_month=r.finish_month, start=r.start, finish=r.finish) for r in records]


def contracts_view(db, a: Access, pid) -> dict:
    p, pm = get_pair(db, a, pid)
    st = settings_of(db, a.user.organization_id)
    locked = st.appendix_lock_after_publish and has_published_plan(db, pid)
    contracts = db.scalars(select(PmContract).where(PmContract.project_id == pid).order_by(PmContract.award_date, PmContract.contract_no))
    records = list(db.scalars(select(PmAppendixActivity).where(PmAppendixActivity.project_id == pid).order_by(PmAppendixActivity.sort)))
    appendix, _, _ = appendix_hierarchy(appendix_model_rows(records), p.start_date, pm.appendix_month_origin, strict_dates=False)
    from app.api.v1.project_contract import completion
    finish = completion(p.start_date, p.schedule_count, p.schedule_unit) if p.start_date and p.schedule_count and p.schedule_unit else None
    gross = float((p.base_value + p.input_tax) / Decimal("10000000")) if p.base_value is not None and p.input_tax is not None else None
    return {
        "defaults": {"contract_no": pm.po_no or "", "award_date": iso(p.loa_date), "value": gross, "start": iso(p.start_date), "finish": iso(finish), "contractor": p.contractor or ""},
        "project": {"id": pid, "code": pm.business_no, "name": p.name},
        "appendix_month_origin": pm.appendix_month_origin,
        "contracts": [contract_json(c) for c in contracts],
        "appendix": [{"id": r.id, "contract_id": r.contract_id, "indent_level": r.indent_level or 0, "grp": r.grp, "name": r.name, "uom": r.uom, "scope_qty": F(r.scope_qty),
                      "weight": F(r.weight), "start": iso(r.start), "finish": iso(r.finish), "start_month": F(r.start_month), "finish_month": F(r.finish_month)} for r in appendix],
        "appendixLocked": bool(locked) and not a.admin,
        "canEdit": a.can_on(pid, "contracts", "edit"), "canCreate": a.can_on(pid, "contracts", "create"),
        "canDelete": a.can_on(pid, "contracts", "delete"),
    }


def own_contract(db, pid, cid) -> PmContract:
    c = db.get(PmContract, cid)
    if not c or c.project_id != pid:
        raise HTTPException(404, "Contract not found")
    return c


def apply_contract(c: PmContract, body: ContractIn):
    if body.start and body.finish and body.finish < body.start:
        raise HTTPException(422, "Contract finish must be on or after its start")
    c.contract_no, c.contractor = body.contract_no.strip(), body.contractor.strip()
    c.executing_agency = body.executing_agency.strip() or body.contractor.strip()
    c.award_date, c.value, c.start, c.finish, c.remarks = body.award_date, D(body.value), body.start, body.finish, body.remarks.strip()


@router.get("/projects/{pid}/contracts")
def get_contracts(pid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("contracts", "view")
    return ok(contracts_view(db, a, pid))


@router.post("/projects/{pid}/contracts", status_code=201)
def add_contract(pid: str, body: ContractIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, _ = get_pair(db, a, pid)
    a.need_on(pid, "contracts", "create")
    c = PmContract(project_id=pid)
    apply_contract(c, body)
    db.add(c)
    db.flush()
    record(db, request, a.user, "monitoring.contract_added", c, new=contract_json(c))
    return ok(contracts_view(db, a, pid), "Contract saved")


@router.put("/projects/{pid}/contracts/{cid}")
def edit_contract(pid: str, cid: str, body: ContractIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    get_pair(db, a, pid)
    a.need_on(pid, "contracts", "edit")
    c = own_contract(db, pid, cid)
    old = contract_json(c)
    apply_contract(c, body)
    db.flush()
    record(db, request, a.user, "monitoring.contract_updated", c, old=old, new=contract_json(c))
    return ok(contracts_view(db, a, pid), "Contract saved")


@router.delete("/projects/{pid}/contracts/{cid}")
def delete_contract(pid: str, cid: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    get_pair(db, a, pid)
    a.need_on(pid, "contracts", "delete")
    c = own_contract(db, pid, cid)
    old = contract_json(c)
    for model in (PmAppendixActivity, PmBillingMilestone):
        for row in db.scalars(select(model).where(model.contract_id == cid)):
            row.contract_id = None
    db.delete(c)
    db.flush()
    record(db, request, a.user, "monitoring.contract_deleted", c, old=old)
    return ok(contracts_view(db, a, pid), "Contract deleted")


@router.put("/projects/{pid}/appendix")
def save_appendix(pid: str, body: AppendixIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Replace the Appendix-2 activity structure (weights must total 100%)."""
    p, pm = get_pair(db, a, pid)
    a.need_on(pid, "contracts", "edit")
    st = settings_of(db, a.user.organization_id)
    if st.appendix_lock_after_publish and has_published_plan(db, pid) and not a.admin:
        raise HTTPException(403, "Appendix-2 is locked because an S-Curve plan has been published (Admin override only)")
    contracts = set(db.scalars(select(PmContract.id).where(PmContract.project_id == pid)))
    existing = {x.id: x for x in db.scalars(select(PmAppendixActivity).where(PmAppendixActivity.project_id == pid))}
    rows = []
    seen_ids = set()
    for i, raw in enumerate(body.rows, start=1):
        if raw.id and raw.id not in existing:
            raise HTTPException(422, f"Row {i}: activity does not belong to this project")
        if raw.id and raw.id in seen_ids:
            raise HTTPException(422, f"Row {i}: duplicate activity")
        if raw.id:
            seen_ids.add(raw.id)
        if raw.contract_id and raw.contract_id not in contracts:
            raise HTTPException(422, f"Row {i} ({raw.name}): unknown contract")
        row = raw.model_copy(deep=True)
        if row.indent_level is None:
            row.indent_level = existing[row.id].indent_level if row.id else 0
        rows.append(row)
    rows, month_origin, _ = appendix_hierarchy(rows, p.start_date, pm.appendix_month_origin, choose_origin=True)
    pm.appendix_month_origin = month_origin
    keep = {r.id for r in rows if r.id}
    for rid, row in existing.items():
        if rid not in keep:
            db.delete(row)
    for i, r in enumerate(rows):
        row = existing.get(r.id) if r.id else None
        if not row:
            row = PmAppendixActivity(project_id=pid)
            db.add(row)
        row.contract_id, row.grp, row.name, row.uom = r.contract_id, r.grp.strip(), r.name.strip(), r.uom.strip()
        row.scope_qty, row.weight, row.start, row.finish, row.sort = D(r.scope_qty), D(r.weight), r.start, r.finish, i
        row.start_month, row.finish_month, row.indent_level = r.start_month, r.finish_month, r.indent_level or 0
    db.flush()
    record(db, request, a.user, "monitoring.appendix_saved", p, new={"activities": len(body.rows), "month_origin": month_origin})
    return ok(contracts_view(db, a, pid), "Appendix-2 saved")


# ------------------------------------------------------------------ billing schedule
class MilestoneIn(Input):
    id: str | None = None
    contract_id: str | None = None
    name: str = Field(min_length=1, max_length=160)
    billing_code: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=4000)
    uom: str | None = Field(default=None, max_length=40)
    total_budget: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=2)
    quantity: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=4)
    unit_rate: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=2)
    line_value: Decimal | None = Field(default=None, ge=0, max_digits=20, decimal_places=2)
    indent_level: int = Field(default=0, ge=0, le=6)
    weight: float = Field(ge=0, le=100)
    amount: float = Field(ge=0, default=0)
    due_date: date | None = None
    completion_date: date | None = None
    status: Literal["Pending", "Due", "Completed", "Billed", "Paid"] = "Pending"
    billed_date: date | None = None
    paid_date: date | None = None
    remarks: str = Field(default="", max_length=1000)


class BillingIn(Input):
    milestones: list[MilestoneIn]


def billing_view(db, a: Access, pid) -> dict:
    p, pm = get_pair(db, a, pid)
    rows = []
    for m in db.scalars(select(PmBillingMilestone).where(PmBillingMilestone.project_id == pid).order_by(PmBillingMilestone.sort, PmBillingMilestone.due_date)):
        rows.append({"id": m.id, "contract_id": m.contract_id, "name": m.name, "weight": F(m.weight), "amount": F(m.amount),
                     "billing_code": m.billing_code, "description": m.description, "uom": m.uom,
                     "total_budget": F(m.total_budget) if m.total_budget is not None else None,
                     "quantity": F(m.quantity) if m.quantity is not None else None, "unit_rate": F(m.unit_rate) if m.unit_rate is not None else None,
                     "line_value": F(m.line_value) if m.line_value is not None else None, "indent_level": m.indent_level,
                     "due_date": iso(m.due_date), "completion_date": iso(m.completion_date), "status": m.status,
                     "billed_date": iso(m.billed_date), "paid_date": iso(m.paid_date), "remarks": m.remarks,
                     "overdue": m.status in ("Pending", "Due") and bool(m.due_date) and m.due_date < a.today})
    tot = lambda sts: round(sum(r["amount"] for r in rows if r["status"] in sts), 2)  # noqa: E731
    contracts = db.scalars(select(PmContract).where(PmContract.project_id == pid))
    return {"project": {"id": pid, "code": pm.business_no, "name": p.name}, "milestones": rows,
            "canEdit": a.can_on(pid, "billing", "edit"),
            "contracts": [{"id": c.id, "contract_no": c.contract_no, "value": F(c.value)} for c in contracts],
            "summary": {"weight": round(sum(r["weight"] for r in rows), 2), "amount": round(sum(r["amount"] for r in rows), 2),
                        "completedWeight": round(sum(r["weight"] for r in rows if r["status"] in ("Completed", "Billed", "Paid")), 2),
                        "billed": tot(("Billed", "Paid")), "paid": tot(("Paid",)), "overdue": sum(1 for r in rows if r["overdue"])}}


@router.get("/projects/{pid}/billing")
def get_billing(pid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("billing", "view")
    return ok(billing_view(db, a, pid))


BILLING_XLSX_COLUMNS = [
    ("S.No.", None), ("Name", "name"), ("Code", "billing_code"), ("Description", "description"),
    ("UOM", "uom"), ("Total Bud. (₹)", "total_budget"), ("Quantity", "quantity"),
    ("Unit Rate (₹)", "unit_rate"), ("Value (₹)", "line_value"), ("Indent level", "indent_level"),
    ("Weight %", "weight"), ("Amount (₹ Cr)", "amount"), ("Due date", "due_date"),
    ("Completion date", "completion_date"), ("Status", "status"), ("Billed date", "billed_date"),
    ("Paid date", "paid_date"), ("Remarks", "remarks"), ("Contract ID", "contract_id"), ("Row ID", "id"),
]


def _billing_signature(data):
    import hashlib, json
    return hashlib.sha256(json.dumps(data["milestones"], sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


@router.get("/projects/{pid}/billing/spreadsheet")
def download_billing_spreadsheet(pid: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from io import BytesIO
    from fastapi.responses import Response
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    a.need("billing", "view")
    data = billing_view(db, a, pid)
    book = Workbook()
    sheet = book.active
    sheet.title = "Billing Schedule"
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(BILLING_XLSX_COLUMNS))
    sheet.cell(1, 1, f"{data['project']['code']} - {data['project']['name']}")
    sheet.append([label for label, _ in BILLING_XLSX_COLUMNS])
    for index, row in enumerate(data["milestones"], 1):
        sheet.append([index if field is None else row.get(field) for _, field in BILLING_XLSX_COLUMNS])
        sheet.cell(index + 2, 2).alignment = Alignment(indent=min(row.get("indent_level") or 0, 15))
        for cell in sheet[index + 2]:
            if isinstance(cell.value, str) and cell.data_type == "f":
                cell.data_type = "s"
    for row in (sheet[1], sheet[2]):
        for cell in row:
            cell.fill = PatternFill("solid", fgColor="214F81")
            cell.font = Font(bold=True, color="FFFFFF")
    for index in range(1, len(BILLING_XLSX_COLUMNS)+1):
        sheet.column_dimensions[get_column_letter(index)].width = 20 if index != 4 else 38
    sheet.column_dimensions["S"].hidden = True
    sheet.column_dimensions["T"].hidden = True
    sheet.freeze_panes = "C3"
    meta = book.create_sheet("Schedule details")
    meta.append(["Project ID", pid])
    meta.append(["Schedule signature", _billing_signature(data)])
    meta.append(["Instructions", "Keep existing row IDs and headings. Add rows below the schedule. Blank fields preserve existing values; enter 0 to clear a number."])
    meta.sheet_state = "hidden"
    output = BytesIO()
    book.save(output)
    return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="billing_schedule.xlsx"'})


@router.post("/projects/{pid}/billing/spreadsheet")
async def upload_billing_spreadsheet(pid: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from io import BytesIO
    from itertools import islice
    from datetime import datetime
    from openpyxl import load_workbook
    from pydantic import ValidationError
    a.need_on(pid, "billing", "edit")
    current = billing_view(db, a, pid)
    content = await request.body()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "Excel file exceeds 5 MB")
    try:
        book = load_workbook(BytesIO(content), read_only=True, data_only=False)
        sheet, meta = book["Billing Schedule"], book["Schedule details"]
        project_id, signature = meta["B1"].value, meta["B2"].value
        rows = list(islice(sheet.iter_rows(min_row=2, values_only=True), 5002))
    except Exception:
        raise HTTPException(422, "Upload a valid Billing Schedule Excel file downloaded from this project")
    if project_id != pid or signature != _billing_signature(current):
        raise HTTPException(409, "The schedule changed or the file belongs to another project. Download a fresh template.")
    if not rows or list(rows[0][:len(BILLING_XLSX_COLUMNS)]) != [label for label, _ in BILLING_XLSX_COLUMNS] or len(rows) > 5001:
        raise HTTPException(422, "Keep the template headings and use no more than 5,000 rows")
    original = {row["id"]: row for row in current["milestones"]}
    changes = {}
    additions = []
    for number, cells in enumerate(rows[1:], 3):
        cells = list(cells) + [None] * max(0, len(BILLING_XLSX_COLUMNS) - len(cells))
        if not any(value not in (None, "") for value in cells[1:]):
            continue
        row_id = cells[19]
        if row_id and (row_id not in original or row_id in changes):
            raise HTTPException(422, f"Row {number}: row ID is invalid or duplicated")
        value = {k: v for k, v in (original.get(row_id) or {}).items() if k != "overdue"}
        if not row_id:
            value.update({"weight":0, "amount":0, "status":"Pending", "remarks":""})
        for index, (_, field) in enumerate(BILLING_XLSX_COLUMNS):
            cell = cells[index]
            if field in (None, "id") or cell in (None, ""):
                continue
            if isinstance(cell, str) and cell.startswith("="):
                raise HTTPException(422, f"Row {number}: formulas are not supported; enter values")
            value[field] = cell.date() if isinstance(cell, datetime) else cell
        try:
            entry = MilestoneIn.model_validate(value)
        except (ValidationError, ValueError, TypeError):
            raise HTTPException(422, f"Row {number}: check the name, dates and non-negative numeric values")
        if row_id:
            changes[row_id] = entry
        else:
            additions.append(entry)
    combined = [changes.get(row["id"]) or MilestoneIn.model_validate({k:v for k,v in row.items() if k != "overdue"}) for row in current["milestones"]] + additions
    result = save_billing(pid, BillingIn(milestones=combined), request, a, db)
    result["message"] = f"Billing schedule uploaded successfully: {len(changes)} updated, {len(additions)} added."
    return result


@router.get("/projects/{pid}/export/{section}/{format}")
def export_contract_section(pid: str, section: Literal["contract", "appendix", "billing"], format: Literal["pdf", "docx"],
                            a: Access = Depends(access), db=Depends(get_db, scope="function")):
    """Export saved project data using the same access checks as the corresponding screen."""
    from io import BytesIO
    from fastapi.responses import StreamingResponse
    window = "billing" if section == "billing" else "contracts"
    a.need(window, "view")
    if section == "billing":
        data = billing_view(db, a, pid)
        titles = ("Milestone", "Contract", "Weight (%)", "Amount (Cr)", "Due date", "Completion date", "Status", "Billed date", "Paid date", "Remarks")
        contract_names = {c["id"]: c["contract_no"] for c in data["contracts"]}
        rows = [[r["name"], contract_names.get(r["contract_id"], ""), r["weight"], r["amount"], r["due_date"], r["completion_date"], r["status"], r["billed_date"], r["paid_date"], r["remarks"]] for r in data["milestones"]]
        title = "Billing Schedule"
    else:
        data = contracts_view(db, a, pid)
        if section == "contract":
            title = "Contract Information"
            titles = ("Contract / LOA", "Contractor / executing agency", "Contract effective date", "Value (Cr)", "Contract finish", "Remarks")
            rows = [[r["contract_no"], r["contractor"] or r["executing_agency"], data["defaults"]["start"], r["value"], r["finish"], r["remarks"]] for r in data["contracts"]]
        else:
            title = "Appendix-2 Activities and Dates"
            titles = ("Group", "Activity", "Schedule start month", "Schedule finish month", "Schedule start date", "Schedule finish date", "Contract")
            contract_names = {c["id"]: c["contract_no"] for c in data["contracts"]}
            rows = [[r["grp"], "-- " * r["indent_level"] + r["name"], r["start_month"], r["finish_month"], r["start"], r["finish"], contract_names.get(r["contract_id"], "")] for r in data["appendix"]]
    project = data["project"]
    output = BytesIO()
    if format == "docx":
        from docx import Document
        doc = Document()
        doc.add_heading(title, 0)
        doc.add_paragraph(f"{project['code']} - {project['name']}")
        if section == "appendix":
            doc.add_paragraph(f"Contract effective date: {data['defaults']['start'] or 'Not set'}")
        if section == "appendix" and rows:
            from docx.enum.section import WD_ORIENT
            from docx.shared import Cm, Pt
            from docx.oxml import OxmlElement
            from docx.oxml.ns import qn
            page = doc.sections[0]
            page.orientation = WD_ORIENT.LANDSCAPE
            page.page_width, page.page_height = Cm(29.7), Cm(21)
            page.left_margin = page.right_margin = Cm(1.3)
            table = doc.add_table(rows=1, cols=len(titles))
            table.style = "Table Grid"
            table.autofit = False
            widths = [Cm(x) for x in (3.5, 6.2, 2.8, 2.8, 3.4, 3.4, 2.5)]
            for col, width in zip(table.columns, widths):
                col.width = width
            for cell, heading, width in zip(table.rows[0].cells, titles, widths):
                cell.width = width
                cell.text = heading
                for run in cell.paragraphs[0].runs:
                    run.bold = True
            header = OxmlElement("w:tblHeader")
            header.set(qn("w:val"), "true")
            table.rows[0]._tr.get_or_add_trPr().append(header)
            for row in rows:
                cells = table.add_row().cells
                for cell, value, width in zip(cells, row, widths):
                    cell.width = width
                    cell.text = str(value) if value is not None and value != "" else "-"
            for table_row in table.rows:
                for cell in table_row.cells:
                    for paragraph in cell.paragraphs:
                        for run in paragraph.runs:
                            run.font.size = Pt(8)
        else:
            for index, row in enumerate(rows, 1):
                doc.add_heading(f"{index}. {row[0] or 'Record'}", level=2)
                for label, value in zip(titles, row):
                    doc.add_paragraph(f"{label}: {value if value is not None and value != '' else '-'}")
        if not rows:
            doc.add_paragraph("No records available.")
        doc.save(output)
        media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    else:
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
        from xml.sax.saxutils import escape
        styles = getSampleStyleSheet()
        story = [Paragraph(escape(title), styles["Title"]), Paragraph(escape(f"{project['code']} - {project['name']}"), styles["Normal"]), Spacer(1, 12)]
        if section == "appendix":
            story.append(Paragraph(escape(f"Contract effective date: {data['defaults']['start'] or 'Not set'}"), styles["Normal"]))
        if section == "appendix" and rows:
            from reportlab.lib import colors
            from reportlab.lib.enums import TA_LEFT
            from reportlab.lib.pagesizes import A4, landscape
            from reportlab.lib.styles import ParagraphStyle
            from reportlab.lib.units import mm
            from reportlab.platypus import LongTable, TableStyle
            cell_style = ParagraphStyle("AppendixCell", parent=styles["Normal"], fontSize=7.5, leading=9.5, alignment=TA_LEFT, wordWrap="CJK")
            heading_style = ParagraphStyle("AppendixHeader", parent=cell_style, fontName="Helvetica-Bold", textColor=colors.white)
            header = [Paragraph(escape(str(v)), heading_style) for v in titles]
            body = [[Paragraph(escape(str(v) if v is not None and v != "" else "-").replace("\n", "<br/>"), cell_style) for v in row] for row in rows]
            table = LongTable([header] + body, colWidths=[34*mm, 61*mm, 27*mm, 27*mm, 32*mm, 32*mm, 28*mm], repeatRows=1, hAlign="LEFT")
            table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#173e6b")), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#b7c4d2")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f6f9")]), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
            story.extend([Spacer(1, 10), table])
            SimpleDocTemplate(output, pagesize=landscape(A4), leftMargin=14*mm, rightMargin=14*mm, topMargin=14*mm, bottomMargin=14*mm).build(story)
        else:
            for index, row in enumerate(rows, 1):
                story.append(Paragraph(escape(f"{index}. {row[0] or 'Record'}"), styles["Heading2"]))
                for label, value in zip(titles, row):
                    text = str(value) if value is not None and value != "" else "-"
                    story.append(Paragraph(f"<b>{escape(label)}:</b> {escape(text)}", styles["Normal"]))
                story.append(Spacer(1, 10))
            if not rows:
                story.append(Paragraph("No records available.", styles["Normal"]))
            SimpleDocTemplate(output).build(story)
        media = "application/pdf"
    output.seek(0)
    return StreamingResponse(output, media_type=media, headers={"Content-Disposition": f'attachment; filename="{section}.{format}"'})


@router.put("/projects/{pid}/billing")
def save_billing(pid: str, body: BillingIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, _ = get_pair(db, a, pid)
    a.need_on(pid, "billing", "edit")
    total = round(sum(m.weight for m in body.milestones), 4)
    if body.milestones and total > 100.0001:
        raise HTTPException(422, f"Milestone weightage cannot exceed 100% (now {total:g}%)")
    contracts = set(db.scalars(select(PmContract.id).where(PmContract.project_id == pid)))
    for i, m in enumerate(body.milestones, start=1):
        if m.contract_id and m.contract_id not in contracts:
            raise HTTPException(422, f"Milestone {i} ({m.name}): unknown contract")
        if m.status in ("Completed", "Billed", "Paid") and not m.completion_date:
            raise HTTPException(422, f"Milestone {i} ({m.name}): completion date is required for status {m.status}")
        if m.status in ("Billed", "Paid") and not m.billed_date:
            raise HTTPException(422, f"Milestone {i} ({m.name}): billed date is required")
        if m.status == "Paid" and not m.paid_date:
            raise HTTPException(422, f"Milestone {i} ({m.name}): paid date is required")
    existing = {x.id: x for x in db.scalars(select(PmBillingMilestone).where(PmBillingMilestone.project_id == pid))}
    keep = {m.id for m in body.milestones if m.id}
    for mid, row in existing.items():
        if mid not in keep:
            db.delete(row)
    for i, m in enumerate(body.milestones):
        row = existing.get(m.id) if m.id else None
        if not row:
            row = PmBillingMilestone(project_id=pid)
            db.add(row)
        row.contract_id, row.name, row.weight, row.amount = m.contract_id, m.name.strip(), D(m.weight), D(m.amount)
        for field in ("billing_code", "description", "uom", "total_budget", "quantity", "unit_rate", "line_value", "indent_level"):
            if field in m.model_fields_set:
                setattr(row, field, getattr(m, field))
        row.due_date, row.completion_date, row.status = m.due_date, m.completion_date, m.status
        row.billed_date, row.paid_date, row.remarks, row.sort = m.billed_date, m.paid_date, m.remarks.strip(), i
    db.flush()
    record(db, request, a.user, "monitoring.billing_saved", p, new={"milestones": len(body.milestones)})
    return ok(billing_view(db, a, pid), "Billing schedule saved")


# ------------------------------------------------------------------ AMR masters
def portfolio(db, a: Access, cat: str):
    pairs = [(p, m) for p, m in pairs_for(db, a) if not m.dropped and R.ONGOING <= m.stage < R.ARCHIVED]
    ctx = build_ctx(db, a, pairs)
    out = []
    for p, m in pairs:
        s = serialize(a, p, m, ctx)
        if s["category"] == cat and s["monitorable"]:
            out.append((p, m, s))
    return out


def fin(db, pid: str, fy: str) -> dict:
    """BE / RE / Actual of the FY and cumulative actual (₹ crore) from the CAPEX summary."""
    from app.models import PmCapex
    rows = {c.fy: c for c in db.scalars(select(PmCapex).where(PmCapex.project_id == pid))}
    c = rows.get(fy)
    return {"be": F(c.be) if c else 0.0, "re": F(c.re) if c else 0.0, "actual": F(c.actual) if c else 0.0,
            "cumActual": round(sum(float(x.actual or 0) for x in rows.values()), 2)}


def agency_from_contract(db, pid) -> str:
    c = db.scalar(select(PmContract).where(PmContract.project_id == pid).order_by(PmContract.award_date).limit(1))
    return (c.executing_agency or c.contractor) if c else ""


class CorporateIn(Input):
    contract_type: Literal["EPC", "BOO", "COM", "BOM"] | None = None
    base_cost: float | None = Field(default=None, ge=0, lt=1000000)
    net_itc: float | None = Field(default=None, ge=0, lt=1000000)
    actual_completion_date: date | None = None
    executing_agency: str = Field(default="", max_length=200)
    sanction_letter_no: str = Field(default="", max_length=120)
    sanction_date: date | None = None
    anticipated_cost: float | None = Field(default=None, ge=0)
    remarks: str = Field(default="", max_length=2000)


@router.get("/amr/corporate")
def corporate_master(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("corporate_amr", "view")
    from app.models import PmCapex
    fy = R.fy_short(a.today)
    projects = portfolio(db, a, "Corporate AMR")
    ids = [p.id for p, _, _ in projects]
    masters = {m.project_id: m for m in db.scalars(select(PmCorporateAmr).where(PmCorporateAmr.project_id.in_(ids)))}
    finances = {}
    for item in db.scalars(select(PmCapex).where(PmCapex.project_id.in_(ids))):
        finances.setdefault(item.project_id, []).append(item)
    agencies = {}
    for contract in db.scalars(select(PmContract).where(PmContract.project_id.in_(ids)).order_by(PmContract.award_date, PmContract.id)):
        agencies.setdefault(contract.project_id, contract.executing_agency or contract.contractor or "")
    rows = []
    for p, pm, s in projects:
        m = masters.get(p.id)
        project_finances = finances.get(p.id, [])
        current = next((c for c in project_finances if c.fy == fy), None)
        financials = {"be": F(current.be) if current else 0.0, "re": F(current.re) if current else 0.0,
                      "actual": F(current.actual) if current else 0.0,
                      "cumActual": round(sum(float(c.actual or 0) for c in project_finances), 2)}
        rows.append({"id": p.id, "code": s["code"], "name": p.name, "dept": s["dept"], "stage": s["stageName"],
                     "status": s["status"], "delayDays": s["delayDays"], "cost": s["effectiveCost"], "costSource": s["costSource"],
                     "finish": s["finish"], "expectedFinish": s["expectedFinish"],
                     "actual_completion_date": iso(p.actual_completion_date or pm.completed_on),
                     "contract_type": p.contract_type, "base_cost": float(p.base_value / Decimal("10000000")) if p.base_value is not None else None,
                     "net_itc": float(p.input_tax / Decimal("10000000")) if p.input_tax is not None else None,
                     "executing_agency": p.contractor or (m.executing_agency if m and m.executing_agency else agencies.get(p.id, "")),
                     "sanction_letter_no": m.sanction_letter_no if m else "", "sanction_date": iso(m.sanction_date) if m else None,
                     "anticipated_cost": F(m.anticipated_cost) if m else None, "remarks": m.remarks if m else "",
                     "updated": f"{m.updated_by} · {m.updated_at:%d-%b-%Y %H:%M}" if m and m.updated_by else "",
                     **financials, "canEdit": a.can_on(p.id, "corporate_amr", "edit")})
    return ok({"fy": fy, "threshold": float(settings_of(db, a.user.organization_id).amr_threshold), "rows": rows})


@router.put("/amr/corporate/{pid}")
def save_corporate(pid: str, body: CorporateIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from app.api.v1.monitoring import corporate_for_certificate, record_completion_date
    from app.services import project_kpa
    p, pm = get_pair(db, a, pid)
    a.need_on(pid, "corporate_amr", "edit")
    if not corporate_for_certificate(db, p, pm):
        raise HTTPException(422, "Select a Corporate AMR project")
    if "contract_type" in body.model_fields_set:
        if body.contract_type == "EPC":
            if (body.base_cost is None) != (body.net_itc is None):
                raise HTTPException(422, "Enter both Basic Cost and ITC for EPC, or leave both unchanged")
            if body.base_cost is not None:
                p.base_value = (Decimal(str(body.base_cost)) * Decimal("10000000")).quantize(Decimal("0.01"))
                p.input_tax = (Decimal(str(body.net_itc)) * Decimal("10000000")).quantize(Decimal("0.01"))
                p.project_value = p.base_value + p.input_tax
            elif p.project_value is None:
                raise HTTPException(422, "Enter Basic Cost and ITC for EPC")
        if body.contract_type in ("BOO", "COM", "BOM") and pm.route not in ("corporate", "board"):
            pm.route = "corporate"
        p.contract_type = body.contract_type
    completed = body.actual_completion_date
    if completed and completed != (p.actual_completion_date or pm.completed_on):
        record_completion_date(db, a, p, pm, completed)
        db.flush()
        project_kpa.safe_sync(db, request, a.user, [pid])
    elif "actual_completion_date" in body.model_fields_set and not completed and (p.actual_completion_date or pm.completed_on):
        raise HTTPException(422, "A completed project must retain its actual completion date")
    m = db.get(PmCorporateAmr, pid) or PmCorporateAmr(project_id=pid)
    db.add(m)
    m.executing_agency, m.sanction_letter_no, m.sanction_date = body.executing_agency.strip(), body.sanction_letter_no.strip(), body.sanction_date
    m.anticipated_cost, m.remarks, m.updated_by = D(body.anticipated_cost), body.remarks.strip(), a.name
    # Contractor Name / Executing Agency are the same business field under different labels.
    if body.executing_agency.strip():
        if len(body.executing_agency.strip()) > 160:
            raise HTTPException(422, "Contractor name must be at most 160 characters")
        p.contractor = body.executing_agency.strip()
        for c in db.scalars(select(PmContract).where(PmContract.project_id == pid)):
            if not c.executing_agency or c.executing_agency == c.contractor:
                c.executing_agency = body.executing_agency.strip()
    db.flush()
    record(db, request, a.user, "monitoring.corporate_amr_saved", p, new=body.model_dump())
    return corporate_master(a, db)


class PlantMasterIn(Input):
    scheme_no: str | None = Field(default=None, max_length=120)
    executing_agency: str = Field(default="", max_length=200)
    remarks: str = Field(default="", max_length=2000)


def last_month(db, pid):
    return db.scalar(select(PmPlantAmrMonthly).where(PmPlantAmrMonthly.project_id == pid).order_by(PmPlantAmrMonthly.month.desc()).limit(1))


@router.get("/amr/plant")
def plant_master(a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("plant_amr_master", "view")
    from app.models import AuditLog, PmCapexPlan, PmCapexRow
    fy = R.fy_short(a.today)
    plan = db.scalar(select(PmCapexPlan).where(PmCapexPlan.organization_id == a.user.organization_id,
        PmCapexPlan.fy == fy, PmCapexPlan.plan_type == "RE", PmCapexPlan.effective.is_(True)))
    activation = db.scalar(select(AuditLog.created_at).where(AuditLog.organization_id == a.user.organization_id,
        AuditLog.entity_type == "PmCapexPlan", AuditLog.entity_id == plan.id,
        AuditLog.action == "monitoring.capex_plan_effective").order_by(AuditLog.created_at.desc()).limit(1)) if plan else None
    # Audit timestamps are UTC; the effective month is the local Indian calendar month.
    local_time = (activation.replace(tzinfo=timezone.utc) if activation and activation.tzinfo is None else activation)
    effective_month = (local_time + timedelta(hours=5, minutes=30)).strftime("%Y-%m") if local_time else None
    show_re = bool(effective_month and effective_month <= a.today.strftime("%Y-%m"))
    re_projects = set(db.scalars(select(PmCapexRow.project_id).where(PmCapexRow.plan_id == plan.id,
        PmCapexRow.project_id.is_not(None)))) if show_re else set()
    rows = []
    for p, pm, s in portfolio(db, a, "Plant Level AMR"):
        m = db.get(PmPlantAmr, p.id)
        last = last_month(db, p.id)
        rows.append({"id": p.id, "code": s["code"], "name": p.name, "dept": s["dept"], "stage": s["stageName"],
                     "status": s["status"], "delayDays": s["delayDays"], "cost": s["effectiveCost"], "costSource": s["costSource"],
                     "start": s["start"], "finish": s["finish"], "expectedFinish": s["expectedFinish"], "progress": s["progress"],
                     "scheme_no": m.scheme_no if m else "", "at_no": pm.po_no or pm.linked_at_no or "",
                     "executing_agency": (m.executing_agency if m and m.executing_agency else p.contractor or agency_from_contract(db, p.id)),
                     "remarks": m.remarks if m else "", "rePlanned": p.id in re_projects,
                     "lastMonth": R.month_label(last.month) if last else None,
                     "lastMonthStatus": R.month_status(p.start_date, p.planned_completion_date, pm.completed_on, last.month, last.expected_finish, a.today) if last else None,
                     **fin(db, p.id, R.fy_short(a.today)), "canEdit": a.can_on(p.id, "plant_amr_master", "edit")})
    return ok({"fy": fy, "showRe": show_re, "reEffectiveMonth": effective_month, "threshold": float(settings_of(db, a.user.organization_id).amr_threshold), "rows": rows})


@router.put("/amr/plant/{pid}")
def save_plant_master(pid: str, body: PlantMasterIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, _ = get_pair(db, a, pid)
    a.need_on(pid, "plant_amr_master", "edit")
    if len(body.executing_agency.strip()) > 160:
        raise HTTPException(422, "Executing agency must be at most 160 characters")
    m = db.get(PmPlantAmr, pid) or PmPlantAmr(project_id=pid)
    db.add(m)
    if body.scheme_no is not None:
        m.scheme_no = body.scheme_no.strip()
    m.executing_agency, m.remarks, m.updated_by = body.executing_agency.strip(), body.remarks.strip(), a.name
    p.contractor = body.executing_agency.strip() or None
    db.flush()
    record(db, request, a.user, "monitoring.plant_amr_saved", p, new=body.model_dump())
    return plant_master(a, db)


# ------------------------------------------------------------------ Plant Level AMR Scheme (monthly)
class MonthlyRow(Input):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    physical_progress: float | None = Field(default=None, ge=0, le=100)
    actual_capex: float | None = Field(default=None, ge=0)
    expected_finish: date | None = None
    edc: float | None = Field(default=None, ge=0)
    idc: float | None = Field(default=None, ge=0)
    remarks: str = Field(default="", max_length=1000)


class MonthlyIn(Input):
    fy: str = Field(pattern=r"^\d{4}-\d{2}$")
    rows: list[MonthlyRow]


def scheme_locks(db, a: Access, fy: str) -> dict[str, str]:
    cur = a.today.strftime("%Y-%m")
    lock_back = settings_of(db, a.user.organization_id).lock_backdated
    out = {}
    for mm in R.months_of(fy):
        if mm > cur:
            out[mm] = "Future month"
        elif mm < cur and lock_back and not a.admin:
            out[mm] = "Backdated month locked"
    return out


def can_scheme(a: Access, pid) -> bool:
    return a.can_on(pid, "plant_amr_scheme", "edit") or a.can_on(pid, "plant_amr_scheme", "create")


def monthly_view(db, a: Access, pid, fy) -> dict:
    p, pm = get_pair(db, a, pid)
    recs = {r.month: r for r in db.scalars(select(PmPlantAmrMonthly).where(PmPlantAmrMonthly.project_id == pid))}
    locks = scheme_locks(db, a, fy)
    capex = {r.m: r for r in db.scalars(select(PmCapexActual).where(PmCapexActual.project_id == pid, PmCapexActual.fy == fy))}
    from app.api.v1.finance import FinAccess, blocked_months
    from app.models import Organization
    finance = FinAccess(db, a.user)
    org = db.get(Organization, a.user.organization_id)
    finance_enabled = not org or (org.modules or {}).get("project_finance", True) is not False or a.user.is_super_admin
    finance_locks = blocked_months(finance, fy)
    cur = a.today.strftime("%Y-%m")
    rows = []
    for index, mm in enumerate(R.months_of(fy)):
        r = recs.get(mm)
        rows.append({"month": mm, "label": R.month_label(mm), "actual_capex": F(capex[index].amount) if index in capex else None, "capex_locked": index in finance_locks, "physical_progress": F(r.physical_progress) if r else None,
                     "expected_finish": iso(r.expected_finish) if r else None, "edc": F(r.edc) if r else None, "idc": F(r.idc) if r else None,
                     "remarks": r.remarks if r else "",
                     "updated": f"{r.updated_by} · {r.updated_at:%d-%b-%Y %H:%M}" if r and r.updated_by else "",
                     "status": R.month_status(p.start_date, p.planned_completion_date, pm.completed_on, mm, r.expected_finish if r else None, a.today)
                     if (r or mm <= cur) else "",
                     "locked": locks.get(mm, "")})
    return {"project": {"id": pid, "code": pm.business_no, "name": p.name, "start": iso(p.start_date), "finish": iso(p.planned_completion_date)},
            "fy": fy, "rows": rows, "canEdit": can_scheme(a, pid), "canEditCapex": finance_enabled and finance.can_edit and can_scheme(a, pid) and pm.stage == R.ONGOING,
            "cumEdc": round(sum(float(r.edc or 0) for r in recs.values()), 2), "cumIdc": round(sum(float(r.idc or 0) for r in recs.values()), 2)}


@router.get("/amr/plant/{pid}/monthly")
def plant_monthly(pid: str, fy: str | None = None, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("plant_amr_scheme", "view")
    return ok(monthly_view(db, a, pid, fy or R.fy_short(a.today)))


@router.put("/amr/plant/{pid}/monthly")
def save_plant_monthly(pid: str, body: MonthlyIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    p, pm = get_pair(db, a, pid)
    if not can_scheme(a, pid):
        raise HTTPException(403, "Your role cannot enter Plant AMR scheme data for this project")
    allowed = set(R.months_of(body.fy))
    locks = scheme_locks(db, a, body.fy)
    old = {r.month: r for r in db.scalars(select(PmPlantAmrMonthly).where(PmPlantAmrMonthly.project_id == pid))}
    from app.api.v1.finance import FinAccess, CapexIn, save_capex
    capex_rows = {r.m: r for r in db.scalars(select(PmCapexActual).where(PmCapexActual.project_id == pid, PmCapexActual.fy == body.fy))}
    capex_values = [float(capex_rows[i].amount) if i in capex_rows else 0.0 for i in range(12)]
    updated_capex = capex_values.copy()
    for row in body.rows:
        if row.month not in allowed:
            raise HTTPException(422, f"{row.month} is not in FY {body.fy}")
        index = R.months_of(body.fy).index(row.month)
        if "actual_capex" in row.model_fields_set:
            updated_capex[index] = row.actual_capex or 0.0
    if updated_capex != capex_values:
        from app.models import Organization
        org = db.get(Organization, a.user.organization_id)
        if org and (org.modules or {}).get("project_finance", True) is False and not a.user.is_super_admin:
            raise HTTPException(403, "Project Finance is not enabled")
        save_capex(CapexIn(key=pid, fy=body.fy, months=updated_capex), request, FinAccess(db, a.user), db)
    changed = []
    for r in body.rows:
        if r.month not in allowed:
            raise HTTPException(422, f"{r.month} is not in FY {body.fy}")
        o = old.get(r.month)
        new = (r.physical_progress, r.expected_finish, r.edc, r.idc, r.remarks.strip())
        prev = (F(o.physical_progress), o.expected_finish, F(o.edc), F(o.idc), o.remarks or "") if o else (None, None, None, None, "")
        if new == prev:
            continue
        if r.month in locks:
            raise HTTPException(403, f"{R.month_label(r.month)}: {locks[r.month]}")
        changed.append((r.month, new))
    for mm, (pp, ef, edc, idc, rem) in changed:
        row = old.get(mm) or PmPlantAmrMonthly(project_id=pid, month=mm)
        db.add(row)
        row.physical_progress, row.expected_finish, row.edc, row.idc, row.remarks, row.updated_by = D(pp), ef, D(edc), D(idc), rem, a.name
    db.flush()
    # The latest month feeds the project record (expected finish; progress until S-Curve plans exist).
    last = last_month(db, pid)
    if last and changed:
        if last.expected_finish:
            pm.expected_finish = last.expected_finish
        if last.physical_progress is not None and pm.stage == R.ONGOING and pid not in active_plan_ids(db, R.fy_short(a.today), [pid]):
            pm.progress = last.physical_progress
            db.add(PmProgressLog(project_id=pid, on_date=a.today, pct=last.physical_progress))
        db.flush()
    record(db, request, a.user, "monitoring.plant_scheme_saved", p, new={"fy": body.fy, "months": [c[0] for c in changed]})
    return ok(monthly_view(db, a, pid, body.fy), "Monthly scheme data saved")
