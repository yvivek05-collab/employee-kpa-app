"""Project Monitoring, stage 4: CAPEX — BE / RE plan versions and approvals, monthly allocations,
actual expenditure. Follows the draft's routers/capex.py: draft → approved → effective (→ locked);
the effective plan sets each project's BE / RE; Plant Level AMR BE / RE entries and backdated
actuals can be locked by Admin (Admin exempt)."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from sqlalchemy import select, func
from app.api.v1.auth import ok
from app.api.v1.monitoring import Access, access, build_ctx, cost_cr, fy_open_check, get_pair, pairs_for, serialize, settings_of
from app.db.session import get_db
from app.models import PmBillingMilestone, PmCapex, PmCapexActual, PmCapexPlan, PmCapexRow, Organization, Project
from app.schemas.foundation import Input
from app.services.audit import record
from app.services import monitoring_rules as R
from app.services.monitoring_capex import DEFAULT_SCHEMES, scheme_group, seed_project_capex

router = APIRouter(prefix="/monitoring/capex", tags=["Project Monitoring – CAPEX"])
f = lambda v: float(v or 0)  # noqa: E731
D = lambda v: Decimal(str(round(v, 4)))  # noqa: E731


def portfolio(db, a: Access):
    """Visible projects with their serialised record (category, report cost, ...)."""
    pairs = pairs_for(db, a)
    ctx = build_ctx(db, a, pairs)
    for p, m in pairs:  # projects registered before CAPEX existed get their phased BE / RE once
        if not db.scalar(select(PmCapex.fy).where(PmCapex.project_id == p.id).limit(1)):
            seed_project_capex(db, p.id, cost_cr(p), p.start_date, p.planned_completion_date)
    return [(p, m, serialize(a, p, m, ctx)) for p, m in pairs]


def plan_or_404(db, a: Access, plan_id) -> PmCapexPlan:
    plan = db.get(PmCapexPlan, plan_id)
    if not plan or plan.organization_id != a.user.organization_id:
        raise HTTPException(404, "CAPEX plan not found")
    return plan


def plan_json(p: PmCapexPlan) -> dict:
    return {"id": p.id, "fy": p.fy, "plan_type": p.plan_type, "version": p.version, "name": p.name, "status": p.status,
            "effective": p.effective, "created_by": p.created_by, "created_at": p.created_at.isoformat() if p.created_at else None,
            "approved_by": p.approved_by, "approved_at": p.approved_at.isoformat() if p.approved_at else None, "remarks": p.remarks}


def load_rows(db, plan_id, amr_categories=None, scheme_projects=None) -> list[dict]:
    rows = [{"id": r.id, "parent_id": r.parent_id, "sort": r.sort, "label": r.label, "project_id": r.project_id,
             "months": ([float(x or 0) for x in (r.months or [])] + [0.0] * 12)[:12]}
            for r in db.scalars(select(PmCapexRow).where(PmCapexRow.plan_id == plan_id).order_by(PmCapexRow.sort))]
    # Older plans can contain COM rows. Promote any children before rolling up totals.
    linked = {r["project_id"] for r in rows if r["project_id"]}
    excluded = set(db.scalars(select(Project.id).where(Project.id.in_(linked), Project.contract_type == "COM"))) if linked else set()
    parents = {r["id"]: r["parent_id"] for r in rows if r["project_id"] in excluded}
    rows = [r for r in rows if r["id"] not in parents]
    for r in rows:
        while r["parent_id"] in parents:
            r["parent_id"] = parents[r["parent_id"]]
    if amr_categories:
        root = next((r for r in rows if not r["project_id"] and r["label"].startswith("B.")), None)
        if root:
            children = [r for r in rows if r["parent_id"] == root["id"] and not r["project_id"]]
            legacy = any(r["label"].startswith("B1. Completed AMR Schemes") for r in children)
            if legacy:
                names = {"B1": "Completed Corporate AMR Schemes", "B2": "Completed Plant Level AMR Schemes",
                         "B3": "Ongoing Corporate AMR Schemes", "B4": "Ongoing Plant Level AMR Schemes"}
                for r in children:
                    old = r["label"].partition(".")[0]
                    mapped = {"B1":"B1", "B2":"B3", "B3":"B4"}.get(old)
                    if mapped:
                        r["label"] = f"{mapped}. {names[mapped]}"
            groups = {r["label"].partition(".")[0]: r for r in children if r["label"].startswith(("B1.", "B2.", "B3.", "B4."))}
            for key, label in (("B1","Completed Corporate AMR Schemes"), ("B2","Completed Plant Level AMR Schemes"),
                               ("B3","Ongoing Corporate AMR Schemes"), ("B4","Ongoing Plant Level AMR Schemes")):
                if key not in groups:
                    group = {"id": f"category-{root['id']}-{key}", "parent_id": root["id"], "sort": len(rows),
                             "label": f"{key}. {label}", "project_id": None, "months": [0.0] * 12}
                    rows.append(group)
                    groups[key] = group
            group_ids = {group["id"] for group in groups.values()}
            existing = {r["project_id"] for r in rows if r["project_id"]}
            for row in rows:
                target = (scheme_projects or {}).get(row["project_id"])
                if row["parent_id"] in group_ids and target and target[0] in groups:
                    row["parent_id"] = groups[target[0]]["id"]
            for pid, (key, name) in (scheme_projects or {}).items():
                if pid not in existing and key == "B1":
                    rows.append({"id": f"completed-{pid}", "parent_id": groups[key]["id"], "sort": len(rows),
                                 "label": name, "project_id": pid, "months": [0.0] * 12})
            positions = {groups[k]["id"]: i for i, k in enumerate(("B1","B2","B3","B4"))}
            rows.sort(key=lambda row: (positions.get(row["id"], 10) if row["parent_id"] == root["id"] else 0))
        siblings = {}
        for row in rows:
            siblings.setdefault(row["parent_id"], []).append(row)
        def ordered(parent_id):
            for row in siblings.get(parent_id, ()):
                yield row
                yield from ordered(row["id"])
        rows = list(ordered(None))
        for i, row in enumerate(rows):
            row["sort"] = i
    level = {}
    for r in rows:
        level[r["id"]] = level.get(r["parent_id"], -1) + 1 if r["parent_id"] else 0
        r["level"] = level[r["id"]]
    children: dict = {}
    for r in rows:
        children.setdefault(r["parent_id"], []).append(r)

    def total(r):  # parent totals = sum of children (bottom-up)
        kids = children.get(r["id"], [])
        if kids:
            r["months"] = [round(sum(x), 2) for x in zip(*[total(k) for k in kids])]
            r["is_group"] = True
        else:
            r["is_group"] = False
        return r["months"]
    for r in children.get(None, []):
        total(r)
    for r in rows:
        r["total"] = round(sum(r["months"]), 2)
    return rows


def categories(db, a: Access) -> dict[str, str]:
    return {p.id: s["category"] for p, _, s in portfolio(db, a) if p.contract_type != "COM"}


def plan_payload(db, a: Access, plan: PmCapexPlan) -> dict:
    from app.api.v1.finance import opening_derived, opening_locked
    port = [item for item in portfolio(db, a) if item[0].contract_type != "COM"]
    scheme_projects = {p.id: (scheme_group(p, m, summary), p.name) for p, m, summary in port
                       if not m.dropped and not (summary["category"] == "Corporate AMR" and p.contract_type in ("COM", "BOM"))}
    rows = load_rows(db, plan.id, {p.id: summary["category"] for p, _, summary in port}, scheme_projects)
    ids = [p.id for p, _, _ in port]
    opening = opening_derived(db, ids, plan.fy)
    for pid, amount in db.execute(select(PmCapex.project_id, PmCapex.opening).where(
            PmCapex.project_id.in_(ids), PmCapex.fy == plan.fy, PmCapex.opening.is_not(None))):
        opening[pid] = float(amount)
    facts = {p.id: {"name": p.name, "gross": (None if s["costSource"] == "Registered estimate" and p.project_value is None else s["effectiveCost"]), "canEditOpening": a.can_on(p.id, "capex", "edit") and not opening_locked(a, plan.fy), "opening": opening.get(p.id, 0)}
             for p, _, s in port}
    info = {p.id: (s["displayNo"], p.name, s["category"]) for p, _, s in port}
    for r in rows:
        if r["project_id"]:
            r["project_code"], r["project_name"], r["category"] = info.get(r["project_id"], ("", "", None))
    monthly = [round(sum(r["months"][m] for r in rows if r["level"] == 0), 2) for m in range(12)]
    st = settings_of(db, a.user.organization_id)
    lock = (plan.plan_type == "BE" and st.lock_be) or (plan.plan_type == "RE" and st.lock_re)
    editable = (plan.status == "draft" and a.has(R.code("capex", "edit"))) or (plan.status == "approved" and a.admin)
    can_approve = a.has(R.code("capex", "approve"))
    return {"projectFacts": facts, "plan": plan_json(plan), "rows": rows, "months": [R.fy_month_label(plan.fy, m) for m in range(12)], "monthly": monthly,
            "total": round(sum(monthly), 2), "canEdit": editable, "plantRowsLocked": bool(lock) and not a.admin,
            "canApprove": can_approve and plan.status == "draft",
            "canMakeEffective": can_approve and plan.status in ("approved", "locked") and not plan.effective,
            "canLock": a.admin and plan.status == "approved", "canUnlock": a.admin and plan.status == "locked",
            "canDelete": a.has(R.code("capex", "delete")) and plan.status == "draft" and not plan.effective}


def sync_summary(db, plan: PmCapexPlan) -> None:
    """Effective plan → per-project BE or RE used by dashboards, AMR masters and reports."""
    col = "be" if plan.plan_type == "BE" else "re"
    for r in load_rows(db, plan.id):
        if r["project_id"] and not r["is_group"]:
            row = db.get(PmCapex, (r["project_id"], plan.fy)) or PmCapex(project_id=r["project_id"], fy=plan.fy, be=Decimal(0), re=Decimal(0), actual=Decimal(0))
            db.add(row)
            setattr(row, col, D(sum(r["months"])))
    db.flush()


# ------------------------------------------------------------------ overview (CAPEX Dashboard)
@router.get("/overview")
def overview(fy: str | None = None, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("capex", "view")
    fy = fy or R.fy_short(a.today)
    port = portfolio(db, a)
    ids = {p.id for p, _, _ in port}
    plans = list(db.scalars(select(PmCapexPlan).where(PmCapexPlan.organization_id == a.user.organization_id, PmCapexPlan.fy == fy)
                            .order_by(PmCapexPlan.plan_type, PmCapexPlan.version)))
    eff = {p.plan_type: p for p in plans if p.effective}
    plan_months = {t: plan_payload(db, a, p)["monthly"] for t, p in eff.items()}
    actual_m = [0.0] * 12
    for r in db.scalars(select(PmCapexActual).where(PmCapexActual.fy == fy, PmCapexActual.project_id.in_(ids or {""}))):
        actual_m[r.m] += f(r.amount)
    billed_m = [0.0] * 12
    for b in db.scalars(select(PmBillingMilestone).where(PmBillingMilestone.project_id.in_(ids or {""}),
                                                          PmBillingMilestone.billed_date.between(R.fy_start(fy), R.fy_end(fy)))):
        billed_m[R.month_index(b.billed_date)] += f(b.amount)
    info = {p.id: (p, m, s) for p, m, s in port}
    projects = []
    for c in db.scalars(select(PmCapex).where(PmCapex.fy == fy, PmCapex.project_id.in_(ids or {""}))):
        p, m, s = info[c.project_id]
        projects.append({"project_id": p.id, "code": s["displayNo"], "name": p.name, "category": s["category"],
                         "group": scheme_group(p, m, s), "gross": s["effectiveCost"], "stage": s["stageName"],
                         "be": f(c.be), "re": f(c.re), "actual": f(c.actual), "dropped": m.dropped})
    projects.sort(key=lambda x: x["code"])
    fys = sorted(set(db.scalars(select(PmCapex.fy).where(PmCapex.project_id.in_(ids or {""})).distinct())) | {fy})
    return ok({"fy": fy, "fys": fys, "plans": [plan_json(p) for p in plans], "effective": {t: p.id for t, p in eff.items()},
               "months": [R.fy_month_label(fy, m) for m in range(12)],
               "monthly": [{"label": R.fy_month_label(fy, m), "be": plan_months.get("BE", [0] * 12)[m], "re": plan_months.get("RE", [0] * 12)[m],
                            "actual": round(actual_m[m], 2), "billed": round(billed_m[m], 2)} for m in range(12)],
               "schemeGroups": [{"key": k, "parent": parent, "label": label} for k, parent, label in DEFAULT_SCHEMES],
               "projects": projects, "canCreate": a.has(R.code("capex", "create")), "canApprove": a.has(R.code("capex", "approve")),
               "admin": a.admin})


# ------------------------------------------------------------------ plans
class PlanCreateIn(Input):
    fy: str = Field(pattern=r"^\d{4}-\d{2}$")
    plan_type: Literal["BE", "RE"]
    copy_from: str | None = None  # plan id, or "projects" to seed from the project portfolio
    remarks: str = Field(default="", max_length=500)


class RowIn(Input):
    id: str | None = None
    level: int = Field(ge=0, le=6)
    label: str = Field(min_length=1, max_length=200)
    project_id: str | None = None
    months: list[float] = Field(min_length=12, max_length=12)


class RowsIn(Input):
    rows: list[RowIn]
    openings: dict[str, Decimal] = Field(default_factory=dict)


def seed_rows_from_projects(db, a: Access, plan: PmCapexPlan) -> None:
    port = sorted(portfolio(db, a), key=lambda item: item[2]["code"])
    parents = {}
    sort = 0
    for key, parent, label in DEFAULT_SCHEMES:
        group = PmCapexRow(plan_id=plan.id, parent_id=parents.get(parent), sort=sort,
                           label=f"{key}. {label}", months=[0.0] * 12)
        db.add(group)
        db.flush()
        parents[key] = group.id
        sort += 1
        for p, m, summary in port:
            if (m.dropped or p.contract_type == "COM"
                    or (summary["category"] == "Corporate AMR" and p.contract_type == "BOM")
                    or key == "B2" or scheme_group(p, m, summary) != key):
                continue
            db.add(PmCapexRow(plan_id=plan.id, parent_id=group.id, sort=sort,
                              label=f"{summary['code']} · {p.name}", project_id=p.id, months=[0.0] * 12))
            sort += 1
    db.flush()


@router.post("/plans", status_code=201)
def create_plan(body: PlanCreateIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("capex", "create")
    fy_open_check(db, a, body.fy)
    org = a.user.organization_id
    version = (db.scalar(select(func.max(PmCapexPlan.version)).where(PmCapexPlan.organization_id == org, PmCapexPlan.fy == body.fy,
                                                                     PmCapexPlan.plan_type == body.plan_type)) or 0) + 1
    plan = PmCapexPlan(organization_id=org, fy=body.fy, plan_type=body.plan_type, version=version, name=f"{body.plan_type} {body.fy} v{version}",
                       status="draft", effective=False, created_by=a.name, remarks=body.remarks.strip())
    db.add(plan)
    db.flush()
    seed_rows_from_projects(db, a, plan)
    record(db, request, a.user, "monitoring.capex_plan_created", plan, new=plan_json(plan))
    return ok(plan_payload(db, a, plan), "Plan version created")


@router.get("/plans/{plan_id}")
def get_plan(plan_id: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("capex", "view")
    return ok(plan_payload(db, a, plan_or_404(db, a, plan_id)))


def _sheet_signature(payload):
    import hashlib, json
    rows = [(r["id"], r["level"], r["label"], r["project_id"], r["months"], r["is_group"]) for r in payload["rows"]]
    value = [payload["plan"]["id"], payload["plan"]["status"], rows]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


@router.get("/plans/{plan_id}/spreadsheet")
def download_plan_sheet(plan_id: str, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from io import BytesIO
    from fastapi.responses import Response
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    a.need("capex", "view")
    plan = plan_or_404(db, a, plan_id)
    payload = plan_payload(db, a, plan)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "CAPEX plan"
    sheet.append(["Scheme / project name", "Gross cost (₹ Cr)", "Actual till last FY (₹ Cr)", *payload["months"], "Total", "Row ID"])
    for index, row in enumerate(payload["rows"]):
        facts = payload["projectFacts"].get(row["project_id"], {})
        end = index + 1
        while end < len(payload["rows"]) and payload["rows"][end]["level"] > row["level"]:
            end += 1
        project_ids = {item["project_id"] for item in payload["rows"][index:end] if item["project_id"]}
        totals = {field: [payload["projectFacts"].get(pid, {}).get(field) for pid in project_ids] for field in ("gross", "opening")}
        summary = {field: sum(v for v in values if v is not None) if any(v is not None for v in values) else None for field, values in totals.items()}
        sheet.append([row.get("project_name") or row["label"], summary["gross"] if row["is_group"] else facts.get("gross"), summary["opening"] if row["is_group"] else facts.get("opening"), *row["months"], row["total"], row["id"]])
        sheet.cell(sheet.max_row, 1).data_type = "s"
        sheet.cell(sheet.max_row, 1).alignment = Alignment(indent=min(row["level"], 15))
        if row["is_group"]:
            for cell in sheet[sheet.max_row]:
                cell.font = Font(bold=True, color="14395B")
                cell.fill = PatternFill("solid", fgColor="E8F2F8")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="104878")
    sheet.freeze_panes = "D2"
    sheet.column_dimensions["A"].width = 48
    for col in range(2, 18):
        sheet.column_dimensions[__import__("openpyxl").utils.get_column_letter(col)].width = 18
    sheet.column_dimensions["Q"].hidden = True
    meta = workbook.create_sheet("Plan details")
    meta.append(["Plan ID", plan.id])
    meta.append(["Plan signature", _sheet_signature(payload)])
    meta.append(["Instructions", "Edit monthly values and eligible project opening actuals. Blank cells keep existing values; enter 0 to clear an amount."])
    meta.sheet_state = "hidden"
    output = BytesIO()
    workbook.save(output)
    return Response(output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="CAPEX_{plan.fy}_{plan.plan_type}.xlsx"'})


@router.post("/plans/{plan_id}/spreadsheet")
async def upload_plan_sheet(plan_id: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    from io import BytesIO
    from math import isfinite
    from openpyxl import load_workbook
    if not a.admin:
        raise HTTPException(403, "Only administrators can upload CAPEX plans")
    a.need("capex", "edit")
    plan = plan_or_404(db, a, plan_id)
    fy_open_check(db, a, plan.fy)
    if plan.status not in ("draft", "approved"):
        raise HTTPException(403, "This plan is locked")
    content = await request.body()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "File exceeds 5 MB")
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=False)
        sheet, meta = workbook["CAPEX plan"], workbook["Plan details"]
        plan_ref, signature = meta["B1"].value, meta["B2"].value
        spreadsheet = list(sheet.iter_rows(values_only=True))
    except Exception:
        raise HTTPException(422, "Upload the completed CAPEX plan Excel file")
    payload = plan_payload(db, a, plan)
    expected_headers = ["Scheme / project name", "Gross cost (₹ Cr)", "Actual till last FY (₹ Cr)", *payload["months"], "Total", "Row ID"]
    if plan_ref != plan.id or signature != _sheet_signature(payload):
        raise HTTPException(409, "The plan has changed or this file belongs to another plan. Download a fresh file.")
    if not spreadsheet or list(spreadsheet[0][:17]) != expected_headers or len(spreadsheet) != len(payload["rows"]) + 1:
        raise HTTPException(422, "The workbook rows or column headings were changed. Download a fresh file.")
    updates, openings = [], []
    for number, (cells, row) in enumerate(zip(spreadsheet[1:], payload["rows"]), start=2):
        if len(cells) < 17 or cells[16] != row["id"] or cells[0] != (row.get("project_name") or row["label"]):
            raise HTTPException(422, f"Row {number}: project or row order was changed")
        if row["is_group"]:
            continue
        if row["project_id"]:
            facts = payload["projectFacts"].get(row["project_id"], {})
            opening = cells[2]
            if opening not in (None, ""):
                if isinstance(opening, bool) or not isinstance(opening, (int, float)) or not isfinite(opening) or opening < 0:
                    raise HTTPException(422, f"Row {number}: actual till last FY must be a non-negative number")
                if round(opening, 4) != round(facts.get("opening", 0), 4):
                    if not facts.get("canEditOpening"):
                        raise HTTPException(403, f"Row {number}: actual till last FY is locked")
                    openings.append((row["project_id"], D(opening), facts.get("opening", 0)))
        values = []
        for month, original in enumerate(row["months"]):
            value = cells[3 + month]
            if value is None or value == "":
                values.append(original)
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value < 0:
                raise HTTPException(422, f"Row {number}: monthly amounts must be non-negative numbers")
            values.append(round(value, 2))
        if values != row["months"]:
            stored = db.get(PmCapexRow, row["id"])
            if not stored or stored.plan_id != plan.id:
                raise HTTPException(422, f"Row {number}: save this project in the plan before editing it in Excel")
            updates.append((stored, values))
    for row, values in updates:
        row.months = values
    for project_id, amount, before in openings:
        summary = db.get(PmCapex, (project_id, plan.fy)) or PmCapex(project_id=project_id, fy=plan.fy, be=0, re=0, actual=0)
        summary.opening = amount
        db.add(summary)
        record(db, request, a.user, "monitoring.capex_opening_saved", plan,
               old={"project_id": project_id, "opening": before},
               new={"project_id": project_id, "fy": plan.fy, "opening": float(amount)})
    db.flush()
    if plan.effective:
        sync_summary(db, plan)
    record(db, request, a.user, "monitoring.capex_spreadsheet_uploaded", plan, new={"rows_updated": len(updates)})
    return ok(plan_payload(db, a, plan), f"CAPEX plan uploaded successfully. {len(updates)} monthly rows and {len(openings)} opening actuals updated.")


@router.put("/plans/{plan_id}/rows")
def save_rows(plan_id: str, body: RowsIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    plan = plan_or_404(db, a, plan_id)
    a.need("capex", "edit")
    fy_open_check(db, a, plan.fy)
    if plan.status == "locked":
        raise HTTPException(403, "This plan is locked")
    if plan.status == "approved" and not a.admin:
        raise HTTPException(403, "Approved plans can only be changed by an administrator")
    st = settings_of(db, a.user.organization_id)
    lock = ((plan.plan_type == "BE" and st.lock_be) or (plan.plan_type == "RE" and st.lock_re)) and not a.admin
    cats = categories(db, a)
    old = {r["id"]: r for r in load_rows(db, plan_id, cats)}
    prev_level = -1
    for i, r in enumerate(body.rows, start=1):
        if r.level > prev_level + 1:
            raise HTTPException(422, f"Row {i} ({r.label}) is indented more than one level below the row above")
        prev_level = r.level
        if r.project_id and r.project_id not in cats:
            raise HTTPException(422, f"Row {i}: unknown project")
        if any(v < 0 for v in r.months):
            raise HTTPException(422, f"Row {i}: amounts cannot be negative")
    is_parent = [i + 1 < len(body.rows) and body.rows[i + 1].level > r.level for i, r in enumerate(body.rows)]
    if not a.admin and R.code("capex", "edit") not in a.role_codes:
        # Planning rights only (Project Manager / Admin's grant): rows of other projects and group rows stay as they are.
        sig = lambda rows: sorted((x["label"].strip(), x["project_id"] or "", tuple(round(v, 2) for v in x["months"]))  # noqa: E731
                                  for x in rows if not (x["project_id"] and a.plans(x["project_id"])))
        before = sig([{"label": o["label"], "project_id": o["project_id"], "months": [0.0] * 12 if o["is_group"] else o["months"]} for o in old.values()])
        after = sig([{"label": r.label, "project_id": r.project_id, "months": [0.0] * 12 if is_parent[i] else r.months} for i, r in enumerate(body.rows)])
        if before != after:
            raise HTTPException(403, "You can change only the rows of the projects you manage or were given planning access to")
    if lock:
        for i, r in enumerate(body.rows):
            o = old.get(r.id) if r.id else None
            proj = r.project_id or (o["project_id"] if o else None)
            if proj and cats.get(proj) == "Plant Level AMR":
                before = o["months"] if o else [0.0] * 12
                if [round(x, 2) for x in r.months] != [round(x, 2) for x in before] and not is_parent[i]:
                    raise HTTPException(403, f"{plan.plan_type} entries for Plant Level AMR projects are locked (row: {r.label})")
    if body.openings:
        from app.api.v1.finance import opening_locked
        if opening_locked(a, plan.fy):
            raise HTTPException(403, "Opening expenditure for this FY is locked")
        linked = {r.project_id for r in body.rows}
        for pid, amount in body.openings.items():
            if pid not in cats or pid not in linked or not amount.is_finite() or amount < 0:
                raise HTTPException(422, "Invalid project or opening expenditure")
            a.need_on(pid, "capex", "edit")
            if lock and cats[pid] == "Plant Level AMR":
                raise HTTPException(403, "Plant Level AMR entries are locked")
            summary = db.get(PmCapex, (pid, plan.fy)) or PmCapex(project_id=pid, fy=plan.fy, be=0, re=0, actual=0)
            before = summary.opening
            summary.opening = amount
            db.add(summary)
            record(db, request, a.user, "monitoring.capex_opening_saved", plan,
                   old={"project_id": pid, "opening": None if before is None else float(before)},
                   new={"project_id": pid, "fy": plan.fy, "opening": float(amount)})
    for row in db.scalars(select(PmCapexRow).where(PmCapexRow.plan_id == plan_id, PmCapexRow.parent_id.is_(None))):
        db.delete(row)  # children follow (ON DELETE CASCADE)
    db.flush()
    db.expire_all()
    plan = plan_or_404(db, a, plan_id)
    stack: list[tuple[int, str]] = []
    for i, r in enumerate(body.rows):
        while stack and stack[-1][0] >= r.level:
            stack.pop()
        row = PmCapexRow(plan_id=plan_id, parent_id=stack[-1][1] if stack else None, sort=i, label=r.label.strip(), project_id=r.project_id,
                         months=[0.0] * 12 if is_parent[i] else [round(v, 2) for v in r.months])
        db.add(row)
        db.flush()
        stack.append((r.level, row.id))
    if plan.effective:
        sync_summary(db, plan)
    record(db, request, a.user, "monitoring.capex_rows_saved", plan, new={"rows": len(body.rows)})
    return ok(plan_payload(db, a, plan), "Plan saved")


def _status_change(db, request, a: Access, plan: PmCapexPlan, action: str):
    record(db, request, a.user, f"monitoring.capex_plan_{action}", plan, new=plan_json(plan))
    return ok(plan_payload(db, a, plan))


@router.post("/plans/{plan_id}/approve")
def approve(plan_id: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    plan = plan_or_404(db, a, plan_id)
    a.need("capex", "approve")
    if plan.status != "draft":
        raise HTTPException(400, "Only draft plans can be approved")
    if not db.scalar(select(PmCapexRow.id).where(PmCapexRow.plan_id == plan_id).limit(1)):
        raise HTTPException(400, "The plan has no rows")
    plan.status, plan.approved_by, plan.approved_at = "approved", a.name, datetime.now(timezone.utc)
    db.flush()
    r = _status_change(db, request, a, plan, "approved")
    r["message"] = "Plan approved"
    return r


@router.post("/plans/{plan_id}/effective")
def make_effective(plan_id: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    plan = plan_or_404(db, a, plan_id)
    a.need("capex", "approve")
    if plan.status not in ("approved", "locked"):
        raise HTTPException(400, "Approve the plan before making it effective")
    for other in db.scalars(select(PmCapexPlan).where(PmCapexPlan.organization_id == plan.organization_id, PmCapexPlan.fy == plan.fy,
                                                      PmCapexPlan.plan_type == plan.plan_type)):
        other.effective = False
    plan.effective = True
    db.flush()
    sync_summary(db, plan)
    r = _status_change(db, request, a, plan, "effective")
    r["message"] = "Plan is now effective"
    return r


@router.post("/plans/{plan_id}/lock")
def lock_plan(plan_id: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    plan = plan_or_404(db, a, plan_id)
    if not a.admin:
        raise HTTPException(403, "Only an administrator can lock plans")
    if plan.status != "approved":
        raise HTTPException(400, "Only approved plans can be locked")
    plan.status = "locked"
    db.flush()
    r = _status_change(db, request, a, plan, "locked")
    r["message"] = "Plan locked"
    return r


@router.post("/plans/{plan_id}/unlock")
def unlock_plan(plan_id: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    plan = plan_or_404(db, a, plan_id)
    if not a.admin:
        raise HTTPException(403, "Only an administrator can unlock plans")
    if plan.status == "locked":
        plan.status = "approved"
        db.flush()
    r = _status_change(db, request, a, plan, "unlocked")
    r["message"] = "Plan unlocked"
    return r


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: str, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    plan = plan_or_404(db, a, plan_id)
    a.need("capex", "delete")
    if plan.status != "draft" or plan.effective:
        raise HTTPException(400, "Only draft, non-effective plans can be deleted")
    old = plan_json(plan)
    db.delete(plan)
    db.flush()
    record(db, request, a.user, "monitoring.capex_plan_deleted", db.get(Organization, a.user.organization_id), old=old)
    return ok({"ok": True}, "Plan deleted")


# ------------------------------------------------------------------ actual expenditure
class ActualsIn(Input):
    fy: str = Field(pattern=r"^\d{4}-\d{2}$")
    project_id: str
    months: list[float] = Field(min_length=12, max_length=12)


def locked_months(db, a: Access, fy: str, cat: str | None) -> list[int]:
    st = settings_of(db, a.user.organization_id)
    if a.admin or not st.lock_backdated or cat != "Plant Level AMR":
        return []
    if a.today > R.fy_end(fy):
        return list(range(12))
    if a.today < R.fy_start(fy):
        return []
    return list(range(R.month_index(a.today)))


@router.get("/actuals")
def get_actuals(fy: str | None = None, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    a.need("capex", "view")
    fy = fy or R.fy_short(a.today)
    port = {p.id: (p, m, s) for p, m, s in portfolio(db, a)}
    data: dict[str, list[float]] = {}
    for r in db.scalars(select(PmCapexActual).where(PmCapexActual.fy == fy, PmCapexActual.project_id.in_(set(port) or {""}))):
        data.setdefault(r.project_id, [0.0] * 12)[r.m] = f(r.amount)
    rows = []
    for c in db.scalars(select(PmCapex).where(PmCapex.fy == fy, PmCapex.project_id.in_(set(port) or {""}))):
        p, m, s = port[c.project_id]
        months = data.get(p.id, [0.0] * 12)
        # 2026-11-20: actuals are entered by Project Finance; Monitoring shows them read-only.
        rows.append({"project_id": p.id, "code": s["displayNo"], "name": p.name, "category": s["category"], "months": months,
                     "total": round(sum(months), 2), "canEdit": False, "lockedMonths": list(range(12))})
    rows.sort(key=lambda x: x["code"])
    return ok({"fy": fy, "months": [R.fy_month_label(fy, m) for m in range(12)], "rows": rows,
               "source": "Entered by Project Finance (Project Finance → CAPEX Actuals)"})


@router.put("/actuals")
def save_actuals(body: ActualsIn, request: Request, a: Access = Depends(access), db=Depends(get_db, scope="function")):
    raise HTTPException(403, "CAPEX actuals are entered by Project Finance (Project Finance → CAPEX Actuals)")
    p, pm = get_pair(db, a, body.project_id)
    a.need_on(p.id, "capex", "edit")
    fy_open_check(db, a, body.fy)
    if any(v < 0 for v in body.months):
        raise HTTPException(422, "Amounts cannot be negative")
    if R.fy_start(body.fy) > a.today and any(body.months):
        raise HTTPException(422, "Actuals cannot be entered for a future financial year")
    cat = categories(db, a).get(p.id)
    old = [0.0] * 12
    rows = {r.m: r for r in db.scalars(select(PmCapexActual).where(PmCapexActual.project_id == p.id, PmCapexActual.fy == body.fy))}
    for m, r in rows.items():
        old[m] = f(r.amount)
    for m in locked_months(db, a, body.fy, cat):
        if round(body.months[m], 2) != round(old[m], 2):
            raise HTTPException(403, f"Backdated actual for {R.fy_month_label(body.fy, m)} is locked (Plant Level AMR)")
    for m, v in enumerate(body.months):
        row = rows.get(m) or PmCapexActual(project_id=p.id, fy=body.fy, m=m)
        db.add(row)
        row.amount, row.updated_by = D(v), a.name
    summary = db.get(PmCapex, (p.id, body.fy)) or PmCapex(project_id=p.id, fy=body.fy, be=Decimal(0), re=Decimal(0), actual=Decimal(0))
    db.add(summary)
    summary.actual = D(sum(body.months))
    db.flush()
    record(db, request, a.user, "monitoring.capex_actuals_saved", p, new={"fy": body.fy, "total_cr": round(sum(body.months), 2)})
    r = get_actuals(body.fy, a, db)
    r["message"] = f"Actuals saved for {pm.business_no or p.name}"
    return r
