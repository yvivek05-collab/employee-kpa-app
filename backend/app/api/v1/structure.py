from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from app.api.v1.performance import administrator, performance_user
from app.api.v1.auth import ok
from app.db.session import get_db
from app.models import StructureVersion, OrganizationLevelType, StructureChange
from app.models.hierarchy import DeletedStructure
from app.schemas.modules import (
    VersionInput,
    StructureAction,
    NodeInput,
    PositionInput,
    PositionAssignmentInput,
    ReportingInput,
    MasterInput,
)
from app.services import structure as service
from app.repositories.foundation import serialize

router = APIRouter(prefix="/performance/structures", tags=["Organization designer"])


def structure_editor(user=Depends(performance_user)):
    """Admin and the employees Admin nominated as Structure Editors (Organisation Structure → Structure Editors)."""
    return service.editor(user)


@router.get("/levels")
def levels(user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    return ok(
        [
            serialize(r)
            for r in db.scalars(
                select(OrganizationLevelType)
                .where(OrganizationLevelType.organization_id == user.organization_id)
                .order_by(OrganizationLevelType.level_order)
            )
        ]
    )


@router.post("/levels", status_code=201)
def add_level(
    data: MasterInput, request: Request, user=Depends(structure_editor), db=Depends(get_db, scope="function")
):
    row = OrganizationLevelType(
        organization_id=user.organization_id,
        created_by=user.id,
        updated_by=user.id,
        **data.model_dump(exclude={"is_closed"}),
    )
    db.add(row)
    db.flush()
    from app.services.audit import record

    record(db, request, user, "structure.level_created", row, new=serialize(row))
    return ok(serialize(row))


@router.get("")
def versions(user=Depends(performance_user), db=Depends(get_db, scope="function")):
    return ok(
        [
            serialize(r)
            for r in db.scalars(
                select(StructureVersion)
                .where(StructureVersion.organization_id == user.organization_id)
                .where(~StructureVersion.id.in_(select(DeletedStructure.structure_id)))
                .where(StructureVersion.status.in_(service.visible_statuses(user)))
                .order_by(StructureVersion.number.desc())
            )
        ]
    )


@router.post("", status_code=201)
def create(
    data: VersionInput,
    request: Request,
    user=Depends(structure_editor),
    db=Depends(get_db, scope="function"),
):
    return ok(serialize(service.create(db, request, user, data)))


@router.get("/hierarchy-directory")
def hierarchy_directory(user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    from app.services.hierarchy import directory
    return ok(directory(db, user))


from pydantic import Field as _Field
from app.schemas.foundation import Input as _Input


class ReportingChangeInput(_Input):
    manager_id: str | None = None
    secondary_manager_id: str | None = None
    reason: str = _Field(default="", max_length=2000)
    # Drag-and-drop in the organisation chart: Area of Responsibility and Effective Date.
    area_of_responsibility: str | None = _Field(default=None, max_length=2000)
    effective_date: date | None = None
    source: str = _Field(default="employee_edit", pattern="^(employee_edit|chart_drag)$")
    keep_secondary: bool = False


@router.get("/reporting/{employee_id}")
def employee_reporting(employee_id: str, user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    """Reporting officers and responsibilities in effect, and any pending change."""
    from app.services.hierarchy import employee_organisation
    return ok(employee_organisation(db, user, employee_id))


@router.put("/reporting/{employee_id}")
def change_employee_reporting(employee_id: str, data: ReportingChangeInput, request: Request, user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    """Request a reporting-officer change; it applies once the draft version is approved and published."""
    from app.services.hierarchy import change_reporting, chart_control
    if not chart_control(db, user):
        raise HTTPException(403, "Organisation chart management is switched off for your company")
    if data.source == "employee_edit" and len(data.reason.strip()) < 3:
        raise HTTPException(422, "Enter a reason of at least 3 characters")
    if data.source == "chart_drag" and (not data.effective_date or not (data.area_of_responsibility or "").strip()):
        raise HTTPException(422, "Enter the Area of Responsibility and the Effective Date")
    return ok(change_reporting(db, request, user, employee_id, data.manager_id or None, data.secondary_manager_id or None, data.reason,
                               area=data.area_of_responsibility, effective_date=data.effective_date, source=data.source,
                               keep_secondary=data.keep_secondary))


@router.get("/{key}/changes")
def version_changes(key: str, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    if not service.can_approve(user):
        raise HTTPException(403, "Structure approval permission is required")
    from app.services.hierarchy import changes
    return ok(changes(db, user, key))


@router.get("/{key}")
def snapshot(
    key: str, as_of: date | None = None, user=Depends(performance_user), db=Depends(get_db, scope="function")
):
    return ok(service.snapshot(db, user, key, as_of))


@router.get('/{key}/hierarchy')
def hierarchy_snapshot(key: str, as_of: date | None = None, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    from app.services.hierarchy import snapshot
    return ok(snapshot(db, user, key, as_of))


from app.schemas.hierarchy import HierarchyInput


@router.put('/{key}/hierarchy')
def hierarchy_save(key: str, data: HierarchyInput, request: Request, user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    from app.services.hierarchy import save
    return ok(save(db, request, user, key, data))


@router.get('/{key}/hierarchy/template')
def hierarchy_template(key: str, user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    from fastapi.responses import Response
    from app.services.hierarchy import snapshot
    from app.services.hierarchy_export import workbook
    data = snapshot(db, user, key)
    return Response(workbook(data, service.snapshot(db, user, key)['nodes'], template=True), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': 'attachment; filename="hierarchy-template.xlsx"'})


@router.post('/{key}/hierarchy/import')
async def hierarchy_import(key: str, request: Request, user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    from app.api.v1.employee_import import uploaded_bytes
    from app.services.hierarchy_export import parse_import
    return ok(parse_import(db, user, key, await uploaded_bytes(request)))


@router.get('/{key}/hierarchy/export/{format}')
def hierarchy_export(key: str, format: str, as_of: date | None = None, user=Depends(performance_user), db=Depends(get_db, scope="function")):
    from fastapi.responses import Response
    from app.services.hierarchy import snapshot
    from app.services.hierarchy_export import export
    content, mime = export(snapshot(db, user, key, as_of), service.snapshot(db, user, key, as_of)['nodes'], format, user)
    return Response(content, media_type=mime, headers={'Content-Disposition': f'attachment; filename="organisation-structure.{format}"'})


@router.get("/{key}/history")
def history(key: str, user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    service.version(db, user, key)
    return ok(
        [
            serialize(r)
            for r in db.scalars(
                select(StructureChange)
                .where(StructureChange.structure_id == key)
                .order_by(StructureChange.created_at.desc())
            )
        ]
    )


@router.post("/{key}/actions/{action}")
def action(
    key: str,
    action: str,
    data: StructureAction,
    request: Request,
    user=Depends(performance_user),
    db=Depends(get_db, scope="function"),
):
    # Approve / return can be done by a structure approver; every other action,
    # and all actions as an override, stay with administrators.
    allowed = service.can_approve(user) if action in ("approve", "reject") else service.is_structure_admin(user)
    if not allowed:
        raise HTTPException(403, "Structure approval permission is required for this action")
    return ok(serialize(service.transition(db, request, user, key, action, data)))


def routes(kind, schema):
    def create(
        key: str,
        data,
        request: Request,
        user=Depends(structure_editor),
        db=Depends(get_db, scope="function"),
    ):
        return ok(serialize(service.save_child(db, request, user, key, kind, data)))

    def update(
        key: str,
        item: str,
        data,
        request: Request,
        user=Depends(structure_editor),
        db=Depends(get_db, scope="function"),
    ):
        return ok(
            serialize(service.save_child(db, request, user, key, kind, data, item))
        )

    create.__annotations__["data"] = schema
    update.__annotations__["data"] = schema
    router.add_api_route(
        "/{key}/" + kind, create, methods=["POST"], name="structure_" + kind + "_create"
    )
    router.add_api_route(
        "/{key}/" + kind + "/{item}",
        update,
        methods=["PUT"],
        name="structure_" + kind + "_update",
    )


for kind, schema in [
    ("nodes", NodeInput),
    ("positions", PositionInput),
    ("assignments", PositionAssignmentInput),
    ("reporting", ReportingInput),
]:
    routes(kind, schema)


@router.get("/{key}/export/{format}")
def export(
    key: str,
    format: str,
    as_of: date | None = None,
    user=Depends(structure_editor),
    db=Depends(get_db, scope="function"),
):
    from fastapi.responses import Response
    from app.services.structure_export import export as render

    content, mime = render(service.snapshot(db, user, key, as_of), format, user)
    return Response(
        content,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="organization-structure.{format}"'
        },
    )


@router.delete("/{key}")
def delete_version(key: str, data: StructureAction, request: Request, user=Depends(structure_editor), db=Depends(get_db, scope="function")):
    row = service.version(db, user, key)
    db.refresh(row, with_for_update=True)
    from app.services.foundation import version_check
    version_check(row, data.version)
    db.add(DeletedStructure(structure_id=key, actor_id=user.id, reason=data.reason))
    service.event(db, request, user, row, 'version.deleted', data.reason, {'number': row.number, 'effective_from': str(row.effective_from)})
    db.flush()
    return ok({'deleted': True})
