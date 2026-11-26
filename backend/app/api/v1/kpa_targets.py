"""KPA Target Sheet (Target Management simplified, 2026-11-19).

One financial-year view (April–March) listing every KPA of the KPA Library — not limited by role —
with its description, UOM, monthly targets Apr..Mar and the annual target where applicable.
"Download Template" gives the same sheet as Excel; "Upload Completed Template" reads it back,
maps rows by KPA Code to the selected financial year, validates (financial year, unknown or duplicate
KPA codes, non-numeric values) and saves only after a clean preview. Every change is kept in the
append-only history and the company audit log. The employee-wise target screens are unchanged."""
from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal, InvalidOperation
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy import select
from app.api.v1.auth import ok
from app.core.permissions import current_user, scopes
from app.db.session import get_db
from app.models import AppraisalCycle, KpaDefinition, KpaFyTarget, KpaFyTargetHistory, MeasurementUnit, User
from app.schemas.foundation import Input
from app.services import performance as perf
from app.services.audit import record

router = APIRouter(prefix="/performance/targets/sheet", tags=["KPA Target Sheet"])
MONTHS = ["Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar"]
HEAD = ["KPA Code", "KPA Name / Description", "UOM", *MONTHS, "Annual Target", "Remarks"]
MAX_ABS = Decimal("1e15")


def fy(cycle) -> str:
    return cycle.name if cycle.name.upper().startswith("FY") else f"FY {cycle.name}"


def can_view(user) -> bool:
    return bool(user.is_super_admin) or perf.is_admin(user) or "organization" in scopes(user, "admin.users") \
        or any(p.permission.code.startswith("targets.rkt.") for g in user.grants for p in g.role.permissions)


def can_edit(user) -> bool:
    return bool(user.is_super_admin) or perf.is_admin(user) \
        or any(p.permission.code == "targets.rkt.manage" for g in user.grants for p in g.role.permissions)


def viewer(user=Depends(current_user)):
    if not can_view(user):
        raise HTTPException(403, "Target Management is available to administrators and target managers")
    return user


def cycle_of(db, user, cycle_id) -> AppraisalCycle:
    c = db.get(AppraisalCycle, cycle_id)
    if not c or c.organization_id != user.organization_id:
        raise HTTPException(404, "Financial year not found")
    return c


def num(v) -> float | None:
    return float(v) if v is not None else None


def sheet(db, user, cycle: AppraisalCycle) -> dict:
    units = {u.id: u.name for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id == user.organization_id))}
    targets = {t.kpa_id: t for t in db.scalars(select(KpaFyTarget).where(KpaFyTarget.cycle_id == cycle.id))}
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.organization_id == user.organization_id))}
    rows = []
    for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == user.organization_id).order_by(KpaDefinition.code)):
        t = targets.get(k.id)
        if not k.is_active and not t:
            continue  # inactive KPAs only where a target was already set (history kept)
        months = list(t.months) if t and t.months else [None] * 12
        total = round(sum(v for v in months if v is not None), 4) if any(v is not None for v in months) else None
        rows.append({"kpa_id": k.id, "code": k.code, "name": k.name, "description": k.description or "", "uom": units.get(k.unit_id, ""),
                     "category": k.category, "frequency": k.reporting_frequency, "aggregation": k.aggregation_method,
                     "active": k.is_active, "months": months, "monthly_total": total,
                     "annual": num(t.annual) if t else None, "remarks": (t.remarks if t else "") or "",
                     "version": t.version if t else None, "updated_by": names.get(t.updated_by) if t else None,
                     "updated_at": t.updated_at.isoformat() if t and t.updated_at else None})
    return {"cycle": {"id": cycle.id, "name": cycle.name, "start": cycle.start_date.isoformat(), "end": cycle.end_date.isoformat(),
                      "status": cycle.status},
            "months": MONTHS, "rows": rows, "can_edit": can_edit(user)}


@router.get("")
def get_sheet(cycle_id: str = Query(), user=Depends(viewer), db=Depends(get_db, scope="function")):
    return ok(sheet(db, user, cycle_of(db, user, cycle_id)))


class ItemIn(Input):
    kpa_id: str
    months: list[float | None] = Field(min_length=12, max_length=12)
    annual: float | None = None
    remarks: str = Field(default="", max_length=1000)


class SaveIn(Input):
    cycle_id: str
    items: list[ItemIn] = Field(max_length=5000)


def _check_number(v, where: str, errors: list) -> float | None:
    if v is None or v == "":
        return None
    try:
        d = Decimal(str(v).replace(",", "").strip())
    except InvalidOperation:
        errors.append(f"{where}: '{v}' is not a number")
        return None
    if not d.is_finite() or abs(d) >= MAX_ABS:
        errors.append(f"{where}: value out of range")
        return None
    return float(round(d, 4))


def apply_items(db, request, user, cycle: AppraisalCycle, items: list[dict], source: str) -> int:
    """items: {kpa_id, months[12], annual, remarks} already validated. Returns the number of KPAs changed."""
    perf.lock(db, user)
    existing = {t.kpa_id: t for t in db.scalars(select(KpaFyTarget).where(KpaFyTarget.cycle_id == cycle.id))}
    changed = 0
    previous, touched = {}, set()
    for it in items:
        t = existing.get(it["kpa_id"])
        if t:
            previous[it["kpa_id"]] = list(t.months or [])
        touched.add(it["kpa_id"])
        new = {"months": it["months"], "annual": it["annual"], "remarks": (it["remarks"] or "").strip() or None}
        old = {"months": list(t.months), "annual": num(t.annual), "remarks": t.remarks} if t else None
        if old == new or (old is None and not any(v is not None for v in new["months"]) and new["annual"] is None and not new["remarks"]):
            continue
        if not t:
            t = KpaFyTarget(organization_id=user.organization_id, cycle_id=cycle.id, kpa_id=it["kpa_id"], created_by=user.id)
            db.add(t)
        t.months, t.annual, t.remarks, t.updated_by = new["months"], (Decimal(str(new["annual"])) if new["annual"] is not None else None), new["remarks"], user.id
        db.flush()
        db.add(KpaFyTargetHistory(target_id=t.id, source=source, old=old, new=new, actor_id=user.id))
        changed += 1
    db.flush()
    # Employees' monthly targets follow the sheet (also fills months never copied before).
    from app.services import sheet_targets
    months_set = sheet_targets.apply(db, user.organization_id, cycle, user.id, kpa_ids=touched, previous=previous)
    record(db, request, user, f"target.sheet_{source}", cycle, new={"financial_year": cycle.name, "kpas_changed": changed,
                                                                    "employee_months_set": months_set})
    return changed


@router.put("")
def save_sheet(body: SaveIn, request: Request, user=Depends(viewer), db=Depends(get_db, scope="function")):
    if not can_edit(user):
        raise HTTPException(403, "Your role cannot change KPA targets")
    cycle = cycle_of(db, user, body.cycle_id)
    kpas = {k.id: k for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == user.organization_id))}
    errors, items, seen = [], [], set()
    for it in body.items:
        k = kpas.get(it.kpa_id)
        if not k:
            errors.append("Unknown KPA in the request")
            continue
        if it.kpa_id in seen:
            errors.append(f"{k.code}: listed twice")
            continue
        seen.add(it.kpa_id)
        items.append({"kpa_id": it.kpa_id, "months": [_check_number(v, f"{k.code} {MONTHS[i]}", errors) for i, v in enumerate(it.months)],
                      "annual": _check_number(it.annual, f"{k.code} Annual", errors), "remarks": it.remarks})
    if errors:
        raise HTTPException(422, "Targets not saved: " + "; ".join(errors[:20]))
    n = apply_items(db, request, user, cycle, items, "screen")
    return ok(sheet(db, user, cycle), f"Targets saved for {n} KPA(s) · {fy(cycle)}" if n else "No changes")


@router.get("/template")
def template(cycle_id: str = Query(), user=Depends(viewer), db=Depends(get_db, scope="function")):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill, Protection
    from openpyxl.worksheet.datavalidation import DataValidation
    cycle = cycle_of(db, user, cycle_id)
    data = sheet(db, user, cycle)
    wb = Workbook()
    ws = wb.active
    ws.title = "KPA Targets"
    ws.append(["KPA Target Template", "Financial Year", cycle.name, "Cycle ID", cycle.id])
    ws.append([f"Fill monthly targets (Apr–Mar) and the annual target where applicable. Do not change KPA Code, the Financial Year or the column order. "
               f"Generated {datetime.now():%d-%m-%Y %H:%M}."])
    ws.append(HEAD)
    navy = PatternFill("solid", fgColor="0F2A4A")
    for c in ws[3]:
        c.font, c.fill, c.alignment = Font(bold=True, color="FFFFFF"), navy, Alignment(wrap_text=True, vertical="center")
    ws["A1"].font = Font(bold=True, size=13)
    ws["B1"].font = ws["D1"].font = Font(bold=True)
    for r in data["rows"]:
        desc = r["name"] + (f" — {r['description']}" if r["description"] else "")
        ws.append([r["code"], desc, r["uom"], *r["months"], r["annual"], r["remarks"]])
    last = ws.max_row
    if last > 3:
        dv = DataValidation(type="decimal", operator="between", formula1="-1000000000000", formula2="1000000000000", allow_blank=True,
                            showErrorMessage=True, errorTitle="Number required", error="Enter a number (leave blank if not applicable)")
        ws.add_data_validation(dv)
        dv.add(f"D4:P{last}")
    unlocked = Protection(locked=False)
    for row in ws.iter_rows(min_row=4, max_row=last, min_col=4, max_col=17):
        for c in row:
            c.protection = unlocked
    ws.protection.sheet = True  # KPA Code / name / UOM / FY are locked (no password: protection prevents accidents only)
    ws.protection.formatColumns = False
    widths = [14, 60, 12, *[10] * 12, 14, 30]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=3, column=i).column_letter].width = w
    ws.freeze_panes = "D4"
    ws.column_dimensions["E"].hidden = False
    buf = io.BytesIO()
    wb.save(buf)
    name = f"KPA_Target_Template_{cycle.name.replace(' ', '_').replace('/', '-')}.xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.post("/upload")
async def upload(request: Request, cycle_id: str = Query(), apply: bool = Query(False), user=Depends(viewer), db=Depends(get_db, scope="function")):
    """Upload Completed Template. apply=false: validate and preview; apply=true: validate again and save."""
    from openpyxl import load_workbook
    if not can_edit(user):
        raise HTTPException(403, "Your role cannot change KPA targets")
    cycle = cycle_of(db, user, cycle_id)
    content = await request.body()
    if not content or len(content) > 10 * 1024 * 1024:
        raise HTTPException(422, "Upload the completed template (.xlsx, up to 10 MB)")
    try:
        wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
    except Exception:
        raise HTTPException(422, "The file is not a readable Excel (.xlsx) workbook")
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    errors: list[str] = []
    warnings: list[str] = []
    if len(rows) < 3 or [str(x or "").strip() for x in rows[2][:len(HEAD)]] != HEAD:
        raise HTTPException(422, "This is not the KPA Target template: download the template again and keep its columns unchanged")
    head = rows[0]
    file_cycle = str(head[4] or "").strip() if len(head) > 4 else ""
    file_fy = str(head[2] or "").strip() if len(head) > 2 else ""
    if file_cycle and file_cycle != cycle.id or (not file_cycle and file_fy != cycle.name):
        raise HTTPException(422, f"The file is for financial year '{file_fy or 'unknown'}', not {cycle.name}. Choose that year or download the template for {cycle.name}")
    units = {u.id: u.name for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id == user.organization_id))}
    kpas = {k.code.strip().casefold(): k for k in db.scalars(select(KpaDefinition).where(KpaDefinition.organization_id == user.organization_id))}
    existing = {t.kpa_id: t for t in db.scalars(select(KpaFyTarget).where(KpaFyTarget.cycle_id == cycle.id))}
    items, seen, preview = [], {}, []
    for n, r in enumerate(rows[3:], start=4):
        r = list(r) + [None] * (len(HEAD) - len(r))
        code = str(r[0] or "").strip()
        if not code and not any(v not in (None, "") for v in r[3:16]):
            continue
        if not code:
            errors.append(f"Row {n}: KPA Code is missing")
            continue
        k = kpas.get(code.casefold())
        if not k:
            errors.append(f"Row {n}: KPA Code '{code}' is not in the KPA Library")
            continue
        if code.casefold() in seen:
            errors.append(f"Row {n}: KPA Code '{code}' is repeated (first on row {seen[code.casefold()]})")
            continue
        seen[code.casefold()] = n
        uom = str(r[2] or "").strip()
        if uom and uom.casefold() != units.get(k.unit_id, "").casefold():
            errors.append(f"Row {n} ({code}): UOM '{uom}' does not match the KPA Library ('{units.get(k.unit_id, '')}')")
            continue
        months = [_check_number(v, f"Row {n} ({code}) {MONTHS[i]}", errors) for i, v in enumerate(r[3:15])]
        annual = _check_number(r[15], f"Row {n} ({code}) Annual Target", errors)
        remarks = str(r[16] or "").strip()[:1000]
        if not k.is_active:
            warnings.append(f"Row {n} ({code}): this KPA is inactive in the library")
        total = sum(v for v in months if v is not None)
        if annual is not None and any(v is not None for v in months) and (k.aggregation_method or "Sum").casefold() in ("sum", "cumulative") \
                and abs(total - annual) > 1e-6:
            warnings.append(f"Row {n} ({code}): monthly total {total:g} differs from the annual target {annual:g}")
        t = existing.get(k.id)
        old = {"months": list(t.months), "annual": num(t.annual), "remarks": t.remarks or ""} if t else {"months": [None] * 12, "annual": None, "remarks": ""}
        new = {"months": months, "annual": annual, "remarks": remarks}
        if old != new:
            preview.append({"row": n, "code": k.code, "name": k.name, "action": "Update" if t else "New"})
        items.append({"kpa_id": k.id, "months": months, "annual": annual, "remarks": remarks})
    if not items and not errors:
        errors.append("The template has no KPA rows")
    result = {"financial_year": cycle.name, "rows": len(items), "changes": preview[:500], "change_count": len(preview),
              "errors": errors[:200], "error_count": len(errors), "warnings": warnings[:200]}
    if apply:
        if errors:
            raise HTTPException(422, f"Upload not saved: {len(errors)} error(s). " + "; ".join(errors[:10]))
        changed = apply_items(db, request, user, cycle, items, "upload")
        return ok({**result, "saved": changed, "sheet": sheet(db, user, cycle)}, f"Template uploaded: targets saved for {changed} KPA(s) · {fy(cycle)}")
    return ok(result, "No errors: review the changes, then save" if not errors else f"{len(errors)} error(s) found – fix the file and upload again")
