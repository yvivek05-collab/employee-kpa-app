from fastapi import APIRouter, Depends, Request, Response, Query, Header
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.permissions import require
from app.services import employee_import as service
from app.api.v1.auth import ok

router = APIRouter(prefix="/employee-import", tags=["Employee import"])


async def uploaded_bytes(request):
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > service.MAX_BYTES:
            from fastapi import HTTPException

            raise HTTPException(413, "Maximum upload size is 2 MB")
    return bytes(content)


@router.get("/template")
def template(user=Depends(require("employee.create", True))):
    return Response(
        service.template(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="employee-import-template.xlsx"'
        },
    )


@router.post("/preview")
async def preview(
    request: Request,
    filename: str = Query(max_length=255),
    create_masters: bool = False,
    plant_name: str = Query(default="", max_length=160),
    user=Depends(require("employee.create", True)),
    db: Session = Depends(get_db, scope="function"),
):
    content = await uploaded_bytes(request)
    rows = service.parse(content, filename)
    result = service.validate_and_save(db, request, user, rows, create_masters=create_masters, plant_name=plant_name)
    result["preview_token"] = (
        service.preview_token(content, user, create_masters, plant_name) if not result["invalid"] else None
    )
    return ok(result)


@router.post("/confirm")
async def confirm(
    request: Request,
    filename: str = Query(max_length=255),
    create_masters: bool = False,
    plant_name: str = Query(default="", max_length=160),
    preview_token: str = Header(alias="X-Import-Preview", max_length=2048),
    user=Depends(require("employee.create", True)),
    db: Session = Depends(get_db, scope="function"),
):
    content = await uploaded_bytes(request)
    service.verify_preview(preview_token, content, user, create_masters, plant_name)
    result = service.validate_and_save(
        db, request, user, service.parse(content, filename), commit=True, create_masters=create_masters, plant_name=plant_name
    )
    return ok(
        result,
        (
            "Import completed"
            if result["imported"]
            else "No records saved. Resolve validation errors and preview again"
        ),
    )
