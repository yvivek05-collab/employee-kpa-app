import csv
import hashlib
import io
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import PurePath
from urllib.parse import quote
import jwt
from fastapi import APIRouter, Depends, Request, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select, func
from openpyxl import Workbook, load_workbook
from app.db.session import get_db
from app.core.permissions import current_user
from app.core.config import settings
from app.models import (
    BusinessRole,
    MeasurementUnit,
    KpaDefinition,
    RoleKpaMapping,
    EmployeeBusinessRole,
    EmployeeKpaPlan,
    MonthlyPerformance,
    PerformanceEvidence,
    PerformanceHistory,
    AppraisalCycle,
    AppraisalPeriod,
    Employee,
    Project,
    ProjectStatus,
    ProjectRole,
    ProjectCategory,
    ProjectAssignment,
)
from app.schemas.performance import (
    BusinessMasterInput,
    UnitInput,
    KpaInput,
    MappingInput,
    RoleAssignmentInput,
    MonthlyInput,
    EvidencedMonthlyInput,
    TargetBatch,
)
from app.schemas.modules import ProjectInput, AssignmentInput, AssignmentChange
from app.services import performance as service
from app.services import projects
from app.repositories.foundation import serialize
from app.api.v1.auth import ok
from app.api.v1.foundation import paging


def performance_user(user=Depends(current_user)):
    if not service.is_admin(user) and not user.employee_id:
        raise HTTPException(403, "An employee-linked account is required")
    return user


def administrator(user=Depends(current_user)):
    return service.admin(user)


router = APIRouter(prefix="/performance", tags=["Performance"])


def listing(rows, params):
    search = params["search"].casefold()
    filtered = [
        r
        for r in rows
        if not search
        or any(search in str(v).casefold() for v in r.values() if v is not None)
    ]
    if params["descending"]:
        filtered.reverse()
    start = (params["page_number"] - 1) * params["page_size"]
    return ok(
        {
            "items": filtered[start : start + params["page_size"]],
            "total": len(filtered),
            "page": params["page_number"],
            "page_size": params["page_size"],
        }
    )


def add_master_routes(path, model, schema):
    def read(params=Depends(paging), user=Depends(administrator), db=Depends(get_db, scope="function")):
        if model is BusinessRole:
            projects.user_roles(db, user.organization_id)
        rows = [
            serialize(r)
            for r in db.scalars(
                select(model)
                .where(model.organization_id == user.organization_id)
                .order_by(model.id)
            )
            # Role lists show only roles created in Users & Roles.
            if model is not BusinessRole or (r.is_active and projects.is_user_role_code(r.code))
        ]
        if model == RoleKpaMapping:
            roles = {
                r.id: r.name
                for r in db.scalars(
                    select(BusinessRole).where(
                        BusinessRole.organization_id == user.organization_id
                    )
                )
            }
            kpas = {
                r.id: r.name
                for r in db.scalars(
                    select(KpaDefinition).where(
                        KpaDefinition.organization_id == user.organization_id
                    )
                )
            }
            for r in rows:
                r.update(
                    role_name=roles.get(r["role_id"]), kpa_name=kpas.get(r["kpa_id"])
                )
        if model == KpaDefinition:
            units = {
                r.id: r.name
                for r in db.scalars(
                    select(MeasurementUnit).where(
                        MeasurementUnit.organization_id == user.organization_id
                    )
                )
            }
            for r in rows:
                r["unit_name"] = units.get(r["unit_id"])
        return listing(rows, params)

    def create(data, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")):
        if model is BusinessRole:
            raise HTTPException(422, "Create roles in Users & Roles; they are used everywhere")
        return ok(serialize(service.save_master(db, request, user, model, data)))

    def update(
        key: str,
        data,
        request: Request,
        user=Depends(administrator),
        db=Depends(get_db, scope="function"),
    ):
        return ok(serialize(service.save_master(db, request, user, model, data, key)))

    create.__annotations__["data"] = schema
    update.__annotations__["data"] = schema
    router.add_api_route("/" + path, read, methods=["GET"], name=path + "_list")
    router.add_api_route(
        "/" + path, create, methods=["POST"], name=path + "_create", status_code=201
    )
    router.add_api_route(
        "/" + path + "/{key}", update, methods=["PUT"], name=path + "_update"
    )


for path, model, schema in [
    ("roles", BusinessRole, BusinessMasterInput),
    ("units", MeasurementUnit, UnitInput),
    ("directory", KpaDefinition, KpaInput),
    ("mappings", RoleKpaMapping, MappingInput),
]:
    add_master_routes(path, model, schema)


@router.get("/role-assignments")
def role_assignments(
    params=Depends(paging), user=Depends(administrator), db=Depends(get_db, scope="function")
):
    result = []
    for r, e, role, p in db.execute(
        select(EmployeeBusinessRole, Employee, BusinessRole, Project)
        .join(Employee, EmployeeBusinessRole.employee_id == Employee.id)
        .join(BusinessRole, EmployeeBusinessRole.role_id == BusinessRole.id)
        .outerjoin(Project, EmployeeBusinessRole.project_id == Project.id)
        .where(EmployeeBusinessRole.organization_id == user.organization_id)
        .order_by(EmployeeBusinessRole.effective_from.desc())
    ):
        result.append(
            {
                **serialize(r),
                "employee_name": e.full_name or e.employee_number,
                "employee_number": e.employee_number,
                "role_name": role.name,
                "project_name": p.name if p else None,
            }
        )
    return listing(result, params)


@router.post("/role-assignments", status_code=201)
def assign_role(
    data: RoleAssignmentInput,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(service.assign_role(db, request, user, data)))


@router.put("/role-assignments/{key}")
def change_role(
    key: str,
    data: RoleAssignmentInput,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(service.assign_role(db, request, user, data, key)))


@router.get("/projects")
def project_list(
    params=Depends(paging), user=Depends(administrator), db=Depends(get_db, scope="function")
):
    return listing(
        [
            serialize(r)
            for r in db.scalars(
                select(Project)
                .where(Project.organization_id == user.organization_id, Project.is_active.is_(True))
                .order_by(Project.name)
            )
        ],
        params,
    )


@router.post("/projects", status_code=201)
def create_project(
    data: ProjectInput,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(projects.save_project(db, request, user, data)))


@router.put("/projects/{key}")
def update_project(
    key: str,
    data: ProjectInput,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(projects.save_project(db, request, user, data, key)))


@router.get("/project-masters/{kind}")
def project_masters(
    kind: str, params=Depends(paging), user=Depends(administrator), db=Depends(get_db, scope="function")
):
    model = {
        "statuses": ProjectStatus,
        "roles": ProjectRole,
        "categories": ProjectCategory,
    }.get(kind)
    if not model:
        raise HTTPException(404, "Master not found")
    if model is ProjectRole:
        # Only roles created in Users & Roles; no built-in project roles.
        return listing([serialize(r) for r in projects.user_roles(db, user.organization_id)], params)
    return listing(
        [
            serialize(r)
            for r in db.scalars(
                select(model).where(model.organization_id == user.organization_id)
            )
        ],
        params,
    )


@router.get("/project-assignments")
def project_assignments(
    employee_id: str | None = None,
    status: str | None = None,
    params=Depends(paging),
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    query = select(ProjectAssignment).where(
        ProjectAssignment.organization_id == user.organization_id
    )
    if employee_id:
        query = query.where(ProjectAssignment.employee_id == employee_id)
    if status:
        query = query.where(ProjectAssignment.status == status)
    return listing(
        projects.enrich_assignments(db, [serialize(r) for r in db.scalars(query)]),
        params,
    )


@router.post("/project-assignments", status_code=201)
def create_project_assignment(
    data: AssignmentInput,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(projects.assign(db, request, user, data)))


@router.post("/project-assignments/{key}/change")
def change_project_assignment(
    key: str,
    data: AssignmentChange,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(projects.change_assignment(db, request, user, key, data)))


@router.get("/cycles")
def cycles(user=Depends(performance_user), db=Depends(get_db, scope="function")):
    query = select(AppraisalCycle).where(
        AppraisalCycle.organization_id == user.organization_id
    )
    result = []
    for cycle in db.scalars(query.order_by(AppraisalCycle.start_date.desc())):
        r = serialize(cycle)
        r["periods"] = [
            serialize(p) for p in sorted(cycle.periods, key=lambda p: p.start_date)
        ]
        result.append(r)
    return ok(result)


@router.get("/plans")
def plans(
    params=Depends(paging),
    employee_id: str | None = None,
    project_id: str | None = None,
    cycle_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    result = service.plan_rows(db, user)
    if employee_id:
        result = [r for r in result if r["employee_id"] == employee_id]
    if project_id:
        result = [r for r in result if r["project_id"] == project_id]
    if cycle_id:
        cycle = projects.scoped(db, AppraisalCycle, cycle_id, user)
        result = [
            r
            for r in result
            if projects.overlaps(
                date.fromisoformat(r["effective_from"]),
                date.fromisoformat(r["effective_to"]) if r["effective_to"] else None,
                cycle.start_date,
                cycle.end_date,
            )
        ]
    return listing(result, params)


@router.get("/plans/{key}")
def plan_detail(key: str, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    service.owned(db, EmployeeKpaPlan, key, user)
    return ok(next(r for r in service.plan_rows(db, user) if r["id"] == key))


@router.get("/monthly")
def monthly(
    params=Depends(paging),
    cycle_id: str | None = None,
    period_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    result = service.monthly_rows(db, user)
    if cycle_id:
        result = [r for r in result if r["cycle_id"] == cycle_id]
    if period_id:
        result = [r for r in result if r["period_id"] == period_id]
    return listing(result, params)


@router.post("/targets")
def target(
    data: MonthlyInput,
    request: Request,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(service.save_monthly(db, request, user, data)))


@router.post("/actuals")
def actual(
    data: MonthlyInput,
    request: Request,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(service.save_monthly(db, request, user, data, True)))


@router.post("/actuals/evidenced")
def evidenced_actual(
    data: EvidencedMonthlyInput,
    request: Request,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    plan, period, _ = service.monthly_context(
        db, user, data.plan_id, data.period_id, True
    )
    row = db.scalar(
        select(MonthlyPerformance).where(
            MonthlyPerformance.plan_id == plan.id,
            MonthlyPerformance.period_id == period.id,
        )
    )
    if not row:
        raise HTTPException(409, "An administrator must set the monthly target first")
    from app.services.workflow import current_evidence

    available = {
        f.id for f in current_evidence(db, row.id) if f.review_status != "Rejected"
    }
    if not set(data.evidence_ids).issubset(available):
        raise HTTPException(
            422,
            "Upload supporting evidence for this KPA and month before saving actuals",
        )
    return ok(serialize(service.save_monthly(db, request, user, data, True)))


def evidence_metadata(row):
    return {
        column.name: getattr(row, column.name)
        for column in row.__table__.columns
        if column.name != "content"
    }


@router.get("/evidence")
def evidence(
    params=Depends(paging),
    monthly_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    query = select(PerformanceEvidence).where(
        service.owned_filter(PerformanceEvidence, user)
    )
    if monthly_id:
        query = query.where(PerformanceEvidence.monthly_id == monthly_id)
    from fastapi.encoders import jsonable_encoder

    contexts = {r["id"]: r for r in service.monthly_rows(db, user)}
    result = []
    for r in db.scalars(query.order_by(PerformanceEvidence.created_at.desc())):
        context = contexts[r.monthly_id]
        result.append(
            {
                **{
                    k: context[k]
                    for k in [
                        "employee_name",
                        "employee_number",
                        "kpa_name",
                        "role_name",
                        "project_name",
                        "cycle_name",
                        "month",
                    ]
                },
                **jsonable_encoder(evidence_metadata(r)),
            }
        )
    return listing(result, params)


@router.post("/monthly/{key}/evidence", status_code=201)
async def upload_evidence(
    key: str,
    request: Request,
    title: str = Query(min_length=2, max_length=160),
    filename: str = Query(min_length=1, max_length=240),
    evidence_date: date = Query(),
    description: str = Query("", max_length=4000),
    correction: bool = False,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    service.lock(db, user)
    row = service.owned(db, MonthlyPerformance, key, user)
    if not correction and row.workflow_status in (
        "Submitted",
        "Resubmitted",
        "Under Review",
        "Approved",
        "Locked",
    ):
        raise HTTPException(409, "Evidence is locked after submission")
    plan, period, cycle = service.monthly_context(
        db,
        user,
        row.plan_id,
        row.period_id,
        not (correction and service.is_admin(user)),
    )
    if not service.is_admin(user) and (
        cycle.status != "Open"
        or not period.start_date
        <= service.today(db, user)
        <= service.actual_edit_deadline(period)
    ):
        raise HTTPException(409, "This month is not open for evidence updates")
    if not period.start_date <= evidence_date <= period.end_date:
        raise HTTPException(422, "Evidence date must fall within the selected month")
    filename = PurePath(filename.replace("\\", "/")).name
    extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    # Rules: Super Admin permitted formats -> Company Admin module rules -> this KPA.
    from app.services import evidence_rules, evidence_files, storage
    from app.services.workflow import current_evidence
    rules = evidence_rules.for_upload(db, user.organization_id, extension, "kpa", plan.kpa_id)
    replacing = getattr(request.state, "replacing_evidence", False)
    if not replacing and len(current_evidence(db, row.id)) >= rules["max_files"]:
        raise HTTPException(422, f"At most {rules['max_files']} evidence files are allowed per KPA per month.")
    upload = await evidence_files.Upload().receive(request.stream(), rules["max_bytes"])
    try:
        if not upload.size:
            raise HTTPException(422, "File is empty")
        # The real content type must match the extension (MIME / signature check).
        if not evidence_files.detected_ok(extension, upload.head):
            raise HTTPException(422, "The file's content does not match its type (." + extension + "). Upload the original file.")
        try:
            storage.check_upload(db, user.organization_id, upload.size)
        except storage.StorageFull as full:
            db.rollback()
            storage.record_full(db, full.organization_id)
            raise
        duration = None
        if rules["category"] == "video":
            duration = evidence_files.video_seconds(upload.path)
            if duration is not None and duration > rules["max_video_seconds"]:
                raise HTTPException(422, f"The video is {duration // 60} min {duration % 60} s long; the maximum allowed is {rules['max_video_seconds'] // 60} min {rules['max_video_seconds'] % 60} s.")
        scan_status = evidence_files.scan(upload.path)
        if scan_status == "infected":
            from app.services.audit import record
            record(db, request, user, "evidence.malware_blocked", plan,
                   new={"file_name": filename, "size": upload.size, "sha256": upload.sha.hexdigest()})
            db.commit()
            raise HTTPException(422, "This file failed the security (malware) scan and was not uploaded.")
        if correction:
            service.reopen_saved_entry(db, request, user, row, period, cycle)
        evidence = PerformanceEvidence(
            organization_id=user.organization_id,
            employee_id=row.employee_id,
            monthly_id=row.id,
            title=title,
            description=description,
            evidence_date=evidence_date,
            file_name=filename,
            media_type=rules["mime"],
            size=upload.size,
            stored_bytes=upload.size,
            sha256=upload.sha.hexdigest(),
            content=b"",
            module="kpa",
            scan_status=scan_status,
            duration_seconds=duration,
            created_by=user.id,
            updated_by=user.id,
        )
        db.add(evidence)
        db.flush()
        evidence.storage_path = upload.keep(user.organization_id, evidence.id)
        db.flush()
    finally:
        upload.discard()  # no-op once the file was moved into place
    from app.models import Organization
    storage.alert(db, db.get(Organization, user.organization_id))  # 80 / 90 / 100 % notices
    from fastapi.encoders import jsonable_encoder

    meta = jsonable_encoder(evidence_metadata(evidence))
    service.history(
        db, request, user, plan, "kpa.evidence_uploaded", "Evidence added", meta
    )
    return ok(meta)


@router.get("/evidence/{key}/download")
def download_evidence(key: str, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    from app.services import evidence_files

    row = service.owned(db, PerformanceEvidence, key, user)
    return evidence_files.response(row)


@router.get("/history")
def history(
    params=Depends(paging),
    plan_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    query = select(PerformanceHistory).where(
        service.owned_filter(PerformanceHistory, user)
    )
    if plan_id:
        query = query.where(PerformanceHistory.plan_id == plan_id)
    names = {p["id"]: p for p in service.plan_rows(db, user)}
    return listing(
        [
            {
                **serialize(r),
                "kpa_name": names[r.plan_id]["kpa_name"],
                "employee_name": names[r.plan_id]["employee_name"],
            }
            for r in db.scalars(query.order_by(PerformanceHistory.created_at.desc()))
        ],
        params,
    )


@router.get("/annual")
def annual(
    params=Depends(paging),
    cycle_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    result = service.annual_rows(db, user)
    if cycle_id:
        result = [r for r in result if r["cycle_id"] == cycle_id]
    return listing(result, params)


@router.get("/dashboard")
def dashboard(user=Depends(performance_user), db=Depends(get_db, scope="function")):
    if not user.show_dashboard and not user.is_super_admin and not any(g.scope == "organization" and any(p.permission.code == "admin.users" for p in g.role.permissions) for g in user.grants):
        raise HTTPException(403, "Dashboard is disabled for this account")
    plans = service.plan_rows(db, user)
    monthly = service.monthly_rows(db, user)
    current = service.today(db, user).strftime("%Y-%m")
    active = [
        p
        for p in plans
        if p["effective_from"] <= str(service.today(db, user))
        and (not p["effective_to"] or p["effective_to"] >= str(service.today(db, user)))
    ]
    current_rows = [r for r in monthly if r["month"].startswith(current)]
    result = {
        "admin": service.is_admin(user),
        "plans": len(active),
        "roles": sorted({p["role_name"] for p in active}),
        "projects": sorted({p["project_name"] for p in active if p["project_name"]}),
        "month": current,
        "months_targeted": len(current_rows),
        "months_updated": sum(r["actual"] is not None for r in current_rows),
        "evidence_count": sum(r["evidence_count"] for r in current_rows),
        "missing_evidence": sum(r["missing_evidence"] for r in current_rows),
        "current_month": current_rows,
    }
    if service.is_admin(user):
        for key, model, condition in [
            ("employees", Employee, Employee.deleted_at.is_(None)),
            ("active_roles", BusinessRole, BusinessRole.is_active.is_(True)),
            ("active_projects", Project, Project.is_active.is_(True)),
            ("kpas", KpaDefinition, KpaDefinition.is_active.is_(True)),
        ]:
            result[key] = db.scalar(
                select(func.count())
                .select_from(model)
                .where(model.organization_id == user.organization_id, condition)
            )
    return ok(result)


def spreadsheet(headers, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Data"
    sheet.append(headers)
    for row in rows:
        sheet.append(
            [
                (
                    ("'" + str(v))
                    if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                    else v
                )
                for v in row
            ]
        )
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        sheet.column_dimensions[column[0].column_letter].width = 24
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue()


@router.get("/targets/template")
def target_template(user=Depends(administrator), db=Depends(get_db, scope="function")):
    return Response(
        spreadsheet(["Plan ID", "Period ID", "Target"], []),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="monthly-target-template.xlsx"'
        },
    )


@router.get("/targets/planning-sheet")
def planning_sheet(cycle_id: str, user=Depends(administrator), db=Depends(get_db, scope="function")):
    cycle = projects.scoped(db, AppraisalCycle, cycle_id, user)
    existing = {
        (r["plan_id"], r["period_id"]): r["target"]
        for r in service.monthly_rows(db, user)
    }
    rows = []
    for plan in service.plan_rows(db, user):
        for period in sorted(cycle.periods, key=lambda p: p.start_date):
            if projects.overlaps(
                date.fromisoformat(plan["effective_from"]),
                (
                    date.fromisoformat(plan["effective_to"])
                    if plan["effective_to"]
                    else None
                ),
                period.start_date,
                period.end_date,
            ):
                rows.append(
                    [
                        plan["id"],
                        period.id,
                        existing.get((plan["id"], period.id)),
                        plan["employee_number"],
                        plan["employee_name"],
                        plan["kpa_name"],
                        plan["role_name"],
                        plan["project_name"],
                        str(period.start_date),
                        plan["unit_name"],
                    ]
                )
    return Response(
        spreadsheet(
            [
                "Plan ID",
                "Period ID",
                "Target",
                "SAIL Personal Number",
                "Employee",
                "KPA",
                "Role",
                "Project",
                "Month",
                "UOM",
            ],
            rows,
        ),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="monthly-target-planning.xlsx"'
        },
    )


def batch_state(db, user, rows):
    state = []
    for item in rows:
        plan, period, cycle = service.monthly_context(
            db, user, item.plan_id, item.period_id, True
        )
        service.validate_value(plan, item.value)
        row = db.scalar(
            select(MonthlyPerformance).where(
                MonthlyPerformance.plan_id == plan.id,
                MonthlyPerformance.period_id == period.id,
            )
        )
        state.append([plan.id, period.id, row.version if row else None])
    return state


def batch_hash(rows, state):
    return hashlib.sha256(
        json.dumps(
            {"rows": [r.model_dump(mode="json") for r in rows], "state": state},
            sort_keys=True,
        ).encode()
    ).hexdigest()


@router.post("/targets/import/preview")
async def preview_targets(
    request: Request, filename: str, user=Depends(administrator), db=Depends(get_db, scope="function")
):
    from app.schemas.performance import UploadRow

    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > 2 * 1024 * 1024:
            raise HTTPException(413, "Upload limit is 2 MB")
    try:
        if filename.lower().endswith(".csv"):
            parsed = list(
                csv.DictReader(io.StringIO(bytes(content).decode("utf-8-sig")))
            )
        elif filename.lower().endswith(".xlsx"):
            import zipfile

            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if sum(i.file_size for i in archive.infolist()) > 20 * 1024 * 1024:
                    raise ValueError("Expanded workbook exceeds 20 MB")
            workbook = load_workbook(
                io.BytesIO(content), read_only=True, data_only=False
            )
            iterator = workbook.active.iter_rows(values_only=True)
            headers = next(iterator)
            parsed = []
            for values in iterator:
                if any(v is not None for v in values):
                    parsed.append(dict(zip(headers, values)))
                if len(parsed) > 500:
                    raise ValueError("Maximum 500 rows per import")
            workbook.close()
        else:
            raise ValueError("Upload CSV or XLSX")
        if not 1 <= len(parsed) <= 500:
            raise ValueError("Upload between 1 and 500 rows")
        rows = []
        errors = []
        seen = set()
        for index, row in enumerate(parsed, 2):
            try:
                if row.get("Target") in (None, ""):
                    continue
                item = UploadRow(
                    plan_id=str(row["Plan ID"]),
                    period_id=str(row["Period ID"]),
                    value=str(row["Target"]),
                )
                if (item.plan_id, item.period_id) in seen:
                    raise ValueError("Duplicate plan and period")
                seen.add((item.plan_id, item.period_id))
                batch_state(db, user, [item])
                rows.append(item)
            except Exception as error:
                errors.append(
                    {
                        "row": index,
                        "message": (
                            error.detail
                            if isinstance(error, HTTPException)
                            else str(error)
                        ),
                    }
                )
        if not rows and not errors:
            errors.append({"row": 0, "message": "Enter at least one Target value"})
    except Exception as error:
        raise HTTPException(422, str(error))
    token = None
    if not errors:
        token = jwt.encode(
            {
                "sub": user.id,
                "org": user.organization_id,
                "kind": "target-preview",
                "digest": batch_hash(rows, batch_state(db, user, rows)),
                "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
            },
            settings().jwt_secret,
            algorithm="HS256",
        )
    names = {r["id"]: r for r in service.plan_rows(db, user)}
    display_rows = [
        {
            "employee": names[r.plan_id]["employee_name"],
            "kpa_code": names[r.plan_id]["kpa_code"],
            "project": names[r.plan_id]["project_name"],
            "month": str(db.get(AppraisalPeriod, r.period_id).start_date),
            "target": r.value,
        }
        for r in rows
    ]
    return ok(
        {
            "rows": [r.model_dump() for r in rows],
            "display_rows": display_rows,
            "errors": errors,
            "token": token,
        }
    )


@router.post("/targets/import/confirm")
def confirm_targets(
    data: TargetBatch, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")
):
    service.lock(db, user)
    try:
        payload = jwt.decode(
            data.token or "", settings().jwt_secret, algorithms=["HS256"]
        )
        if (
            payload["sub"] != user.id
            or payload["org"] != user.organization_id
            or payload["kind"] != "target-preview"
            or payload["digest"]
            != batch_hash(data.rows, batch_state(db, user, data.rows))
        ):
            raise ValueError()
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(
            409, "Preview expired or records changed. Validate the file again"
        )
    for item in data.rows:
        service.save_monthly(
            db, request, user, MonthlyInput(**item.model_dump()), importing=True
        )
    return ok({"imported": len(data.rows)})


@router.get("/export/{kind}")
def export(
    kind: str,
    format: str = "csv",
    cycle_id: str | None = None,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    from app.api.v1.workflow import page_enabled

    if not page_enabled(user, "reports"):
        raise HTTPException(403, "Reports are disabled for this account")
    if kind == "directory":
        service.admin(user)
        rows = [
            serialize(r)
            for r in db.scalars(
                select(KpaDefinition).where(
                    KpaDefinition.organization_id == user.organization_id
                )
            )
        ]
        columns = [
            "code",
            "name",
            "description",
            "unit_id",
            "evidence_required",
            "is_active",
        ]
    elif kind in ("monthly", "annual", "missing-evidence"):
        rows = (
            service.annual_rows(db, user)
            if kind == "annual"
            else service.monthly_rows(db, user)
        )
        if cycle_id:
            rows = [r for r in rows if r["cycle_id"] == cycle_id]
        if kind == "missing-evidence":
            rows = [r for r in rows if r["missing_evidence"]]
        columns = [
            "employee_number",
            "employee_name",
            "department_id",
            "role_name",
            "project_name",
            "kpa_code",
            "kpa_name",
            "unit_name",
            "cycle_name",
        ] + (
            ["annual_target", "annual_actual", "months_updated", "evidence_count"]
            if kind == "annual"
            else ["month", "target", "actual", "evidence_count", "status"]
        )
    else:
        raise HTTPException(404, "Report not found")
    values = [[r.get(c) for c in columns] for r in rows]
    if format == "xlsx":
        content = spreadsheet(columns, values)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif format == "csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(
            [
                [
                    (
                        "'" + str(v)
                        if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                        else v
                    )
                    for v in row
                ]
                for row in values
            ]
        )
        content = stream.getvalue().encode("utf-8-sig")
        mime = "text/csv"
    elif format == "pdf":
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A3, landscape
        from reportlab.platypus import (
            SimpleDocTemplate,
            Paragraph,
            Spacer,
            LongTable,
            TableStyle,
        )
        from reportlab.lib.styles import getSampleStyleSheet
        from xml.sax.saxutils import escape

        stream = io.BytesIO()
        styles = getSampleStyleSheet()
        small = styles["BodyText"]
        small.fontSize = 7
        small.leading = 9
        table = LongTable(
            [
                [
                    Paragraph(escape(str(c).replace("_", " ").title()), small)
                    for c in columns
                ]
            ]
            + [
                [Paragraph(escape(str(v if v is not None else "")), small) for v in row]
                for row in values
            ],
            repeatRows=1,
            colWidths=[(landscape(A3)[0] - 60) / len(columns)] * len(columns),
        )
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e4eeeb")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cccccc")),
                ]
            )
        )

        def footer(canvas, document):
            canvas.setFont("Helvetica", 8)
            canvas.drawString(
                30, 15, f"SAIL Rourkela Steel Plant | {kind} | Page {document.page}"
            )

        SimpleDocTemplate(
            stream,
            pagesize=landscape(A3),
            leftMargin=30,
            rightMargin=30,
            topMargin=30,
            bottomMargin=30,
        ).build(
            [
                Paragraph(
                    "SAIL Rourkela Steel Plant — " + kind.replace("-", " ").title(),
                    styles["Title"],
                ),
                Paragraph(
                    escape(
                        f"Generated by {user.full_name} on {datetime.now(timezone.utc).isoformat()}"
                    ),
                    small,
                ),
                Spacer(1, 12),
                table,
            ],
            onFirstPage=footer,
            onLaterPages=footer,
        )
        content = stream.getvalue()
        mime = "application/pdf"
    else:
        raise HTTPException(422, "Choose csv, xlsx or pdf")
    return Response(
        content,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{kind}.{format}"'},
    )


@router.get("/directory/template")
def directory_template(user=Depends(administrator)):
    return Response(
        spreadsheet(
            ["KPA Code", "KPA Name", "Description", "UOM Code", "Evidence Required"],
            [["KPA001", "Example output", "Replace this example row", "NOS", "true"]],
        ),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="kpa-directory-template.xlsx"'
        },
    )


@router.post("/directory/import/{action}")
async def import_directory(
    action: str,
    request: Request,
    filename: str,
    user=Depends(administrator),
    db=Depends(get_db, scope="function"),
):
    from app.api.v1.employee_import import uploaded_bytes
    from app.services.performance_import import (
        directory_rows,
        directory_state,
        save_directory,
    )

    if action not in ("preview", "confirm"):
        raise HTTPException(404, "Action not found")
    content = await uploaded_bytes(request)
    service.lock(db, user)
    rows, errors = directory_rows(db, user, content, filename)
    digest = hashlib.sha256(
        json.dumps(directory_state(rows), sort_keys=True).encode()
    ).hexdigest()
    if action == "confirm":
        try:
            token = jwt.decode(
                request.headers.get("X-Import-Preview", ""),
                settings().jwt_secret,
                algorithms=["HS256"],
            )
            if (
                errors
                or token["sub"] != user.id
                or token["org"] != user.organization_id
                or token["kind"] != "directory-preview"
                or token["digest"] != digest
            ):
                raise ValueError()
        except (jwt.PyJWTError, ValueError, KeyError):
            raise HTTPException(
                409, "Preview expired or records changed. Validate the file again"
            )
        save_directory(db, request, user, rows)
        return ok({"imported": len(rows)})
    token = None
    if not errors:
        token = jwt.encode(
            {
                "sub": user.id,
                "org": user.organization_id,
                "kind": "directory-preview",
                "digest": digest,
                "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
            },
            settings().jwt_secret,
            algorithm="HS256",
        )
    return ok(
        {
            "rows": [
                {
                    "code": r["data"].code,
                    "name": r["data"].name,
                    "unit": r["unit"],
                    "action": "Update" if r["id"] else "Create",
                }
                for r in rows
            ],
            "errors": errors,
            "token": token,
        }
    )
