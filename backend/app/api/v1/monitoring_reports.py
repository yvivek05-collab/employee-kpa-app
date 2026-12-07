"""Reports of Project Monitoring and Project PPM (2026-11-21), each on screen and as Excel (.xlsx) / Word (.docx).

Access
* Project Monitoring → Reports: Admin or a role with pm.reports.view; projects as in Monitoring (own / all projects).
* Project PPM → Reports: Admin or a role with ppm.reg.view; ppm.reg.all sees every project, others the projects
  assigned to them (same rule as the PPM registers).
Every export is audited."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from app.api.v1.auth import ok
from app.core.permissions import current_user
from app.db.session import get_db
from app.models import Organization
from app.services import monitoring_rules as R
from app.services import pm_reports as PR
from app.services.audit import record
from app.services.report_export import safe_name, to_docx, to_xlsx, to_pdf, to_pptx

router = APIRouter(tags=["Project Monitoring – reports"])
PPM_KEYS = {"mos-capex", "physical-financial", "capex-pmc", "weekly", "physical-pmc", "progress-summary", "dpr-summary", "dpr-daily",
            "capex-report", "corporate-amr", "plant-amr"}
MON_KEYS = PPM_KEYS


def report_access(module: str):
    def dep(user=Depends(current_user), db=Depends(get_db, scope="function")):
        from app.api.v1.monitoring import Access
        a = Access(db, user)
        if module == "monitoring":
            if not a.has("pm.reports.view"):
                raise HTTPException(403, "Your role does not have access to Project Monitoring reports")
        else:
            from app.api.v1.registers import RegAccess
            org = db.get(Organization, user.organization_id)
            if org and (org.modules or {}).get("project_ppm", True) is False and not user.is_super_admin:
                raise HTTPException(403, "The Project PPM module is not enabled for your company")
            ra = RegAccess(db, user, "ppm")
            if not ra.has("view"):
                raise HTTPException(403, "Project PPM has not been allocated to you. Ask Admin for access.")
            if ra.all:
                a.all_projects = True
            a.mine = a.mine | ra.mine
        a.module = module
        return a
    return dep


def keys_for(module: str) -> set[str]:
    return MON_KEYS if module == "monitoring" else PPM_KEYS


def catalog(module: str, a, db) -> dict:
    ctx = PR.Ctx(db, a, R.fy_short(a.today), default_month(a.today))
    projects = []
    for p in ctx.projects:
        if p.leaf and p.stage >= R.ONGOING:
            projects.append({"id": p.id, "name": p.name, "no": p.no, "category": p.cat, "hasPlan": bool(p.plan), "ongoing": p.stage == R.ONGOING})
    projects.sort(key=lambda x: (x["category"], x["name"]))
    y0 = int(R.fy_short(a.today)[:4])
    fys = [f"{y}-{(y + 1) % 100:02d}" for y in range(y0 - 3, y0 + 2)]
    reports = [c for c in PR.CATALOG if c["key"] in keys_for(module)]
    return {"reports": reports, "projects": projects, "fys": fys, "fy": R.fy_short(a.today), "month": default_month(a.today),
            "today": a.today.isoformat(), "months": R.MONTHS}


def default_month(today) -> int:
    """Last closed month (MoS format); in April that is April itself (the FY has no earlier month)."""
    return max(R.month_index(today) - 1, 0)


def make(db, a, key: str, fy: str | None, month: int | None, project_id: str | None, view: str, report_date: date | None = None) -> dict:
    if key not in keys_for(a.module):
        raise HTTPException(404, "Unknown report")
    fy = fy or R.fy_short(a.today)
    if len(fy) != 7 or fy[4] != "-":
        raise HTTPException(422, "FY must look like 2026-27")
    ctx = PR.Ctx(db, a, fy, default_month(a.today) if month is None else month)
    if report_date is not None:
        if key != "weekly" or not ctx.month_start <= report_date <= min(ctx.month_end, a.today):
            raise HTTPException(422, "Choose a report date in the selected month, up to today.")
        ctx.report_date = ctx.as_on = report_date
    org = db.get(Organization, a.user.organization_id)
    ctx.org_name = org.name if org else ""
    out = PR.build(ctx, key, project_id, view)
    out["generated"] = f"Generated {datetime.now():%d-%m-%Y %H:%M} by {a.name}"
    return out


def endpoints(module: str, prefix: str):
    dep = report_access(module)

    @router.get(f"{prefix}/reports/catalog", name=f"{module}_report_catalog")
    def get_catalog(a=Depends(dep), db=Depends(get_db, scope="function")):
        return ok(catalog(module, a, db))

    @router.get(f"{prefix}/reports/{{key}}", name=f"{module}_report")
    def get_report(key: str, request: Request, fy: str | None = None, month: int | None = Query(None, ge=0, le=11),
                   report_date: date | None = None, project_id: str | None = None, view: Literal["monthly", "quarterly", "fy"] = "monthly",
                   format: Literal["json", "xlsx", "docx", "pptx", "pdf"] = "json", a=Depends(dep), db=Depends(get_db, scope="function")):
        rep = make(db, a, key, fy, month, project_id, view, report_date)
        if format == "json":
            return ok(rep)
        rep["subtitle"] = rep["subtitle"] + [rep["generated"]]
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        name = f"{safe_name(rep['title'])}_{stamp}"
        record(db, request, a.user, f"{module}.report_exported", db.get(Organization, a.user.organization_id),
               new={"report": key, "format": format, "report_date": report_date.isoformat() if report_date else None, "fy": fy, "month": month, "project_id": project_id})
        renderer, media_type = {
            "xlsx": (to_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "docx": (to_docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            "pptx": (to_pptx, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
            "pdf": (to_pdf, "application/pdf"),
        }[format]
        return Response(renderer(rep), media_type=media_type,
                        headers={"Content-Disposition": f'attachment; filename="{name}.{format}"'})


endpoints("monitoring", "/monitoring")
endpoints("ppm", "/ppm")
