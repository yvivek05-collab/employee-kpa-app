from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Request, Query, Response
from sqlalchemy import select, or_, func
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.models import (
    Organization,
    OrganizationNode,
    Employee,
    AssignmentHistory,
    AppraisalCycle,
    AppraisalPeriod,
    AuditLog,
    Role,
)
from app.core.permissions import require, employee_filter, scoped_employee
from app.schemas.foundation import (
    OrganizationInput,
    NodeInput,
    EmployeeInput,
    EmployeeDetailsInput,
    EmployeeDeleteInput,
    CycleInput,
    AccountInput,
)
from app.services import foundation as service
from app.repositories.foundation import page, serialize
from app.api.v1.auth import ok

router = APIRouter(tags=["Foundation"])


@router.put("/employees/{key}/classification")
def classify_employee(key: str, employee_type: Literal["Regular Employee", "Executing Agency", "Support Team"],
                      request: Request, user=Depends(require("admin.users", True)),
                      db: Session = Depends(get_db, scope="function")):
    from fastapi import HTTPException
    from app.services.audit import record
    employee = db.scalar(select(Employee).where(Employee.id == key,
        Employee.organization_id == user.organization_id, Employee.deleted_at.is_(None)).with_for_update())
    if not employee:
        raise HTTPException(404, "Employee not found")
    previous = employee.employee_type
    employee.employee_type = employee_type
    record(db, request, user, "employee.classification_changed", employee,
           old={"employee_type": previous}, new={"employee_type": employee_type})
    db.flush()
    return ok({"id": employee.id, "employee_type": employee_type})


def paging(
    page_number: int = Query(1, alias="page", ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str = Query("", max_length=160),
    descending: bool = False,
):
    return {
        "page_number": page_number,
        "page_size": page_size,
        "search": search,
        "descending": descending,
    }


def listing(db, model, filters, params, order, search_fields):
    params = dict(params)
    search = params.pop("search")
    if search:
        filters.append(
            or_(
                *(
                    getattr(model, field).icontains(search, autoescape=True)
                    for field in search_fields
                )
            )
        )
    return ok(page(db, model, filters, order=order, **params))


@router.get("/organizations")
def organizations(
    params=Depends(paging),
    user=Depends(require("organization.view")),
    db: Session = Depends(get_db, scope="function"),
):
    return listing(
        db,
        Organization,
        [Organization.id == user.organization_id],
        params,
        "name",
        ["name", "code"],
    )


@router.post("/organizations", status_code=201)
def create_org(
    data: OrganizationInput,
    request: Request,
    user=Depends(require("organization.create", True)),
    db: Session = Depends(get_db, scope="function"),
):
    return ok(serialize(service.save(db, request, user, Organization, data)))


@router.put("/organizations/{key}")
def edit_org(
    key: str,
    data: OrganizationInput,
    request: Request,
    user=Depends(require("organization.edit", True)),
    db: Session = Depends(get_db, scope="function"),
):
    return ok(serialize(service.save(db, request, user, Organization, data, key)))


@router.get("/organization-nodes")
def nodes(
    kind: (
        Literal["plant", "department", "section", "designation", "grade", "location"]
        | None
    ) = None,
    params=Depends(paging),
    user=Depends(require("organization.view")),
    db: Session = Depends(get_db, scope="function"),
):
    filters = [OrganizationNode.organization_id == user.organization_id]
    if kind:
        filters.append(OrganizationNode.kind == kind)
    return listing(db, OrganizationNode, filters, params, "name", ["code", "name"])


@router.post("/organization-nodes", status_code=201)
def create_node(
    data: NodeInput,
    request: Request,
    user=Depends(require("organization.edit", True)),
    db: Session = Depends(get_db, scope="function"),
):
    return ok(serialize(service.save_node(db, request, user, data)))


@router.put("/organization-nodes/{key}")
def edit_node(
    key: str,
    data: NodeInput,
    request: Request,
    user=Depends(require("organization.edit", True)),
    db: Session = Depends(get_db, scope="function"),
):
    return ok(serialize(service.save_node(db, request, user, data, key)))


@router.post("/organization-nodes/{key}/standard-departments")
def standard_departments(
    key: str,
    request: Request,
    user=Depends(require("organization.edit", True)),
    db: Session = Depends(get_db, scope="function"),
):
    """Load the organisation's standard department list under one plant; safe to repeat."""
    from fastapi import HTTPException
    from app.services import department_catalog

    plant = db.get(OrganizationNode, key)
    if not plant or plant.organization_id != user.organization_id:
        raise HTTPException(404, "Plant not found")
    try:
        return ok(department_catalog.install(db, request, user, plant))
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.get("/employees")
def employees(
    order: Literal["full_name", "employee_number", "created_at"] = "employee_number",
    status: str | None = None,
    department_id: str | None = None,
    designation_name: str | None = None,
    params=Depends(paging),
    user=Depends(require("employee.view")),
    db: Session = Depends(get_db, scope="function"),
):
    filters = [employee_filter(db, user)]
    if status:
        filters.append(Employee.status == status)
    if department_id:
        filters.append(Employee.department_id == department_id)
    if designation_name:
        filters.append(
            Employee.designation_id.in_(
                select(OrganizationNode.id).where(
                    OrganizationNode.organization_id == user.organization_id,
                    OrganizationNode.kind == "designation",
                    func.lower(func.trim(OrganizationNode.name)) == designation_name.strip().lower(),
                )
            )
        )
    result = listing(
        db,
        Employee,
        filters,
        params,
        order,
        ["employee_number", "plant_employee_id", "full_name", "email", "mobile"],
    )
    service.add_employee_identifiers(db, user, result["data"]["items"])
    return result


@router.get("/employees/facets")
def employee_facets(
    user=Depends(require("employee.view")),
    db: Session = Depends(get_db, scope="function"),
):
    """Distinct names in the employees visible to this user."""
    visible = employee_filter(db, user)

    def names_for(column, kind):
        names = db.scalars(
            select(OrganizationNode.name)
            .join(Employee, column == OrganizationNode.id)
            .where(
                visible,
                OrganizationNode.organization_id == user.organization_id,
                OrganizationNode.kind == kind,
            )
        ).all()
        unique = {}
        for name in names:
            cleaned = name.strip()
            if cleaned:
                unique.setdefault(cleaned.casefold(), cleaned)
        return sorted(unique.values(), key=str.casefold)

    return ok({
        "departments": names_for(Employee.department_id, "department"),
        "designations": names_for(Employee.designation_id, "designation"),
    })


@router.get("/employees/{key}")
def employee(
    key: str, user=Depends(require("employee.view")), db: Session = Depends(get_db, scope="function")
):
    return ok(
        service.add_employee_identifiers(
            db, user, [serialize(scoped_employee(db, user, key))]
        )[0]
    )


@router.get("/employees/{key}/history")
def employee_history(
    key: str,
    params=Depends(paging),
    user=Depends(require("employee.view")),
    db: Session = Depends(get_db, scope="function"),
):
    scoped_employee(db, user, key)
    return listing(
        db,
        AssignmentHistory,
        [AssignmentHistory.employee_id == key],
        params,
        "effective_from",
        ["reason"],
    )


@router.post("/employees", status_code=201)
def create_employee(
    data: EmployeeDetailsInput | EmployeeInput,
    request: Request,
    user=Depends(require("employee.create", True)),
    db: Session = Depends(get_db, scope="function"),
):
    if isinstance(data, EmployeeDetailsInput):
        data = service.simple_employee_input(db, user, data)
    return ok(serialize(limited(db, lambda: service.save_employee(db, request, user, data))))


def limited(db, action):
    """Run an employee change; if the company user limit refused it, keep a notice for the
    Company Admin and the Super Admin (the change itself is rolled back)."""
    from app.services.tenancy import UserLimitReached, record_limit_notice
    try:
        return action()
    except UserLimitReached as exc:
        db.rollback()
        record_limit_notice(db, exc.organization_id)
        raise


@router.put("/employees/{key}")
def edit_employee(
    key: str,
    data: EmployeeDetailsInput | EmployeeInput,
    request: Request,
    user=Depends(require("employee.edit", True)),
    db: Session = Depends(get_db, scope="function"),
):
    if isinstance(data, EmployeeDetailsInput):
        data = service.simple_employee_input(db, user, data, key)
    return ok(serialize(limited(db, lambda: service.save_employee(db, request, user, data, key))))


@router.get("/appraisal-cycles")
def cycles(
    params=Depends(paging),
    user=Depends(require("cycle.view")),
    db: Session = Depends(get_db, scope="function"),
):
    return listing(
        db,
        AppraisalCycle,
        [AppraisalCycle.organization_id == user.organization_id],
        params,
        "start_date",
        ["name", "status"],
    )


@router.post("/appraisal-cycles", status_code=201)
def create_cycle(
    data: CycleInput,
    request: Request,
    user=Depends(require("cycle.manage", True)),
    db: Session = Depends(get_db, scope="function"),
):
    return ok(serialize(service.save_cycle(db, request, user, data)))


@router.put("/appraisal-cycles/{key}")
def edit_cycle(
    key: str,
    data: CycleInput,
    request: Request,
    user=Depends(require("cycle.manage", True)),
    db: Session = Depends(get_db, scope="function"),
):
    return ok(serialize(service.save_cycle(db, request, user, data, key)))


@router.get("/appraisal-cycles/{key}/periods")
def periods(
    key: str, user=Depends(require("cycle.view")), db: Session = Depends(get_db, scope="function")
):
    service.scoped(db, AppraisalCycle, key, user)
    return ok(
        [
            serialize(row)
            for row in db.scalars(
                select(AppraisalPeriod)
                .where(AppraisalPeriod.cycle_id == key)
                .order_by(AppraisalPeriod.start_date)
            )
        ]
    )


@router.get("/audit-logs")
def audit(
    params=Depends(paging),
    user=Depends(require("audit.view", True)),
    db: Session = Depends(get_db, scope="function"),
):
    from app.api.v1.platform import archive_filter

    hide = archive_filter(db, user.organization_id)  # entries archived by the Super Admin
    return listing(
        db,
        AuditLog,
        [AuditLog.organization_id == user.organization_id] + ([hide] if hide is not None else []),
        params,
        "created_at",
        ["action", "entity_type"],
    )


@router.get("/audit-logs/export")
def audit_export(
    request: Request,
    date_from: date | None = None,
    date_to: date | None = None,
    action: str | None = Query(None, max_length=100),
    search: str | None = Query(None, max_length=160),
    user=Depends(require("audit.view", True)),
    db: Session = Depends(get_db, scope="function"),
):
    """The audit log as an Excel workbook (the log itself cannot be deleted)."""
    from app.services.data_admin import audit_workbook

    content, _ = audit_workbook(db, request, user, date_from, date_to, action, search)
    name = f"audit-log-{date.today():%Y-%m-%d}.xlsx"
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/roles")
def roles(user=Depends(require("admin.users", True)), db: Session = Depends(get_db, scope="function")):
    return ok(
        [
            {
                "id": role.id,
                "name": role.name,
                "permissions": [p.permission.code for p in role.permissions],
            }
            # System Administrator / Super Admin are never listed (2026-11-20)
            for role in db.scalars(select(Role).where((Role.organization_id==user.organization_id)|(Role.organization_id.is_(None)&Role.name.not_in(("System Administrator","Super Admin")))).order_by(Role.name))
        ]
    )


@router.post("/accounts", status_code=201)
def provision(
    data: AccountInput,
    request: Request,
    user=Depends(require("admin.users", True)),
    db: Session = Depends(get_db, scope="function"),
):
    return ok(service.provision(db, request, user, data))


@router.delete("/employees/{key}")
def delete_employee(
    key: str,
    data: EmployeeDeleteInput,
    request: Request,
    user=Depends(require("employee.delete", True)),
    db: Session = Depends(get_db, scope="function"),
):
    service.delete_employee(db, request, user, key, data)
    return ok(message="Employee deleted. History retained and linked login disabled")


@router.get("/audit-logs/integrity")
def audit_integrity(user=Depends(require("audit.view", True)), db: Session = Depends(get_db, scope="function")):
    """Is this company's audit log intact? (recomputes the sealed hash chain)"""
    from app.services.audit_chain import verify
    return ok(verify(db, user.organization_id))
