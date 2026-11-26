import hashlib, json
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import APIRouter, Depends, Request, HTTPException, Response
from sqlalchemy import select
from app.api.v1.auth import ok
from app.api.v1.performance import administrator
from app.api.v1.employee_import import uploaded_bytes
from app.db.session import get_db
from app.core.config import settings
from app.models import MeasurementUnit
from app.services import kpa_library as lib
from app.services.performance_import import parse_file

router=APIRouter(prefix='/performance/library',tags=['KPA Library'])


def company_admin(user=Depends(administrator)):
    """Download / upload of the KPA Library is for Admin only (2026-11-20): Super Admin or a
    company administrator (Users & Roles rights), not every KPA Library manager."""
    from app.api.v1.home import is_admin
    if not is_admin(user):
        raise HTTPException(403,'Only Admin can download or upload the KPA Library')
    return user


@router.get('')
def read(user=Depends(administrator),db=Depends(get_db, scope="function")):
    return ok(lib.listing(db,user))
@router.get('/options')
def options(user=Depends(administrator),db=Depends(get_db, scope="function")):
    return ok({'roles':[r.name for r in lib.roles(db,user) if r.organization_id == user.organization_id],'units':[{'code':u.code,'name':u.name} for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id==user.organization_id,MeasurementUnit.is_active.is_(True)))]})
@router.post('')
def save(data: lib.LibraryInput,request:Request,user=Depends(administrator),db=Depends(get_db, scope="function")):
    row=lib.save(db,request,user,data)
    return ok({'id':row.id,'version':row.version,'code':row.code})
@router.get('/template')
def template(user=Depends(company_admin)):
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill
    import io
    book=Workbook();ws=book.active;ws.title='KPA Library';ws.append(lib.HEADERS);ws.freeze_panes='A2'
    for c in ws[1]: c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='173354');ws.column_dimensions[c.column_letter].width=28
    buf=io.BytesIO();book.save(buf)
    return Response(buf.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="kpa-library-template.xlsx"'})
class ExportInput(lib.Input):
    ids: list[str] | None = None  # the rows shown after column filters; None = every KPA


@router.post('/export')
def export(data: ExportInput, request: Request, user=Depends(company_admin), db=Depends(get_db, scope="function")):
    """The KPA list as Excel: the template's six columns plus attachment / project-wise flags."""
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill
    from app.services.audit import record
    import io
    rows=lib.listing(db,user)
    if data.ids is not None:
        wanted=set(data.ids);rows=[r for r in rows if r.get('id') in wanted]
    headers=list(lib.HEADERS)+['Attachment Required','Project-wise']
    book=Workbook();ws=book.active;ws.title='KPA List';ws.append(headers);ws.freeze_panes='A2'
    for c in ws[1]: c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='173354');ws.column_dimensions[c.column_letter].width=28
    for r in rows:
        ws.append([str(r.get(h) or '') for h in lib.HEADERS]+['Yes' if r.get('evidence_required') else 'No','Yes' if r.get('project_wise') else 'No'])
    ws.auto_filter.ref=ws.dimensions
    record(db,request,user,'kpa.library_exported',user,new={'rows':len(rows)})
    buf=io.BytesIO();book.save(buf)
    return Response(buf.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename="kpa-list.xlsx"'})


@router.post('/import/{action}')
async def upload(action:str,filename:str,request:Request,user=Depends(company_admin),db=Depends(get_db, scope="function")):
    if action not in ('preview','confirm'): raise HTTPException(404,'Unknown action')
    content=await uploaded_bytes(request)
    try: source=parse_file(content,filename)
    except Exception as exc: raise HTTPException(422,str(exc))
    rows=[];errors=[];seen=set()
    for index,row in enumerate(source,2):
        try:
            if set(row)!=set(lib.HEADERS): raise ValueError('Use the six exact column headers from the template')
            data=lib.LibraryInput(**{k:str(v).strip() if v is not None else '' for k,v in row.items()})
            if any(str(v).startswith('=') for v in row.values()): raise ValueError('Formulas are not accepted')
            lib.resolve(db,user,data)
            code=data.KPA_CODE.casefold()
            if code in seen: raise ValueError('Duplicate KPA_CODE in upload: '+data.KPA_CODE)
            seen.add(code);rows.append(data)
        except Exception as exc: errors.append({'row':index,'message':str(getattr(exc,'detail',exc))})
    digest=hashlib.sha256(content).hexdigest()
    state=hashlib.sha256(json.dumps(lib.listing(db,user),sort_keys=True).encode()).hexdigest()
    token=None
    if action=='confirm':
        try:
            claims=jwt.decode(request.headers.get('X-Import-Preview',''),settings().jwt_secret,algorithms=['HS256'])
            if errors or any(claims.get(k)!=v for k,v in {'sub':user.id,'org':user.organization_id,'digest':digest,'state':state,'purpose':'kpa-library'}.items()): raise ValueError()
        except (jwt.PyJWTError,ValueError): raise HTTPException(409,'Preview expired or records changed. Preview again.')
        from app.services import performance as perf
        with perf.deferred_sync(db,request,user):  # employees are re-synced once, not after every KPA
            for data in rows:
                lib.save(db,request,user,data)
        return ok({'imported':len(rows)})
    if not errors: token=jwt.encode({'sub':user.id,'org':user.organization_id,'digest':digest,'state':state,'purpose':'kpa-library','exp':datetime.now(timezone.utc)+timedelta(minutes=15)},settings().jwt_secret,algorithm='HS256')
    return ok({'rows':[r.model_dump() for r in rows],'errors':errors,'token':token})


class SimpleKpaInput(lib.Input):
    DARPAN_DEPT_CODE: str | None = lib.Field(default=None,max_length=40)
    DARPAN_DEPT_NAME: str | None = lib.Field(default=None,max_length=160)
    KPA_CODE: str | None = lib.Field(default=None,min_length=1,max_length=40,pattern=r'^[A-Za-z0-9_-]+$')
    KPA_UNIT: str | None = lib.Field(default=None,min_length=1,max_length=160)
    evidence_required: bool | None = None
    project_wise: bool | None = None
    assign_to_pm: bool | None = None
    pm_scope: str | None = lib.Field(default=None, pattern=r'^(ongoing|selected)$')
    pm_projects: list[str] | None = lib.Field(default=None, max_length=500)
    KPA_NAME: str = lib.Field(min_length=2, max_length=160)
    Role: str = lib.Field(default='', max_length=80)
    id: str | None = None
    version: int | None = None


@router.post('/edit')
def simple_save(data: SimpleKpaInput, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")):
    from app.models import KpaDefinition
    from uuid import uuid4
    from app.services import performance as perf
    perf.lock(db,user)
    existing = db.get(KpaDefinition, data.id) if data.id else None
    if data.id and (not existing or existing.organization_id != user.organization_id):
        raise HTTPException(404, 'KPA not found')
    if existing and data.version != existing.version:
        raise HTTPException(409, 'KPA changed. Reload before saving.')
    unit = db.get(MeasurementUnit, existing.unit_id) if existing else db.scalar(select(MeasurementUnit).where(MeasurementUnit.organization_id==user.organization_id, MeasurementUnit.code=='NOS', MeasurementUnit.is_active.is_(True)))
    if not unit:
        raise HTTPException(422, 'No default number unit is configured')
    row = lib.save(db,request,user,lib.LibraryInput(
        DARPAN_DEPT_CODE=data.DARPAN_DEPT_CODE if data.DARPAN_DEPT_CODE is not None else ((existing.darpan_dept_code or '') if existing else ''),
        DARPAN_DEPT_NAME=data.DARPAN_DEPT_NAME if data.DARPAN_DEPT_NAME is not None else ((existing.darpan_dept_name or '') if existing else ''),
        KPA_CODE=data.KPA_CODE or (existing.code if existing else 'KPA_'+uuid4().hex[:16]),
        KPA_NAME=data.KPA_NAME.strip(), KPA_UNIT=data.KPA_UNIT or unit.code, Role=data.Role, version=data.version, evidence_required=data.evidence_required, project_wise=data.project_wise,
        assign_to_pm=data.assign_to_pm, pm_scope=data.pm_scope, pm_projects=data.pm_projects), key=data.id, replace_role=bool(data.id))
    return ok({'id':row.id,'version':row.version,'code':row.code})


class BulkEditInput(lib.Input):
    """Change many KPAs at once (Admin only). Every field left out (None) stays as it is on each KPA."""
    ids: list[str] = lib.Field(min_length=1, max_length=2000)
    KPA_UNIT: str | None = lib.Field(default=None, min_length=1, max_length=160)
    DARPAN_DEPT_CODE: str | None = lib.Field(default=None, max_length=40)
    DARPAN_DEPT_NAME: str | None = lib.Field(default=None, max_length=160)
    role_mode: str | None = lib.Field(default=None, pattern=r'^(add|replace|remove)$')  # with Role
    Role: str | None = lib.Field(default=None, max_length=80)
    evidence_required: bool | None = None
    project_wise: bool | None = None
    assign_to_pm: bool | None = None
    pm_scope: str | None = lib.Field(default=None, pattern=r'^(ongoing|selected)$')
    pm_projects: list[str] | None = lib.Field(default=None, max_length=500)


@router.post('/bulk-edit')
def bulk_edit(data: BulkEditInput, request: Request, user=Depends(company_admin), db=Depends(get_db, scope="function")):
    from app.models import KpaDefinition, BusinessRole, RoleKpaMapping
    from app.schemas.performance import MappingInput
    from app.services import performance as perf
    perf.lock(db, user)
    if len(set(data.ids)) != len(data.ids):
        raise HTTPException(422, 'Select distinct KPAs')
    role = None
    if data.role_mode:
        role = next((r for r in lib.roles(db, user) if r.name.casefold() == (data.Role or '').strip().casefold()), None)
        if not role:
            raise HTTPException(422, 'Choose a role from Users & Roles')
    rows = []
    for key in data.ids:
        kpa = db.get(KpaDefinition, key)
        if not kpa or kpa.organization_id != user.organization_id or not kpa.is_active:
            raise HTTPException(404, 'KPA not found (it may have been deleted). Reload the list')
        rows.append(kpa)
    units = {u.id: (u.name if u.code.startswith('CUSTOM_') else u.code) for u in db.scalars(select(MeasurementUnit).where(MeasurementUnit.organization_id == user.organization_id))}
    changed = 0
    with perf.deferred_sync(db, request, user):  # employees are re-synced once, not after every KPA
      for kpa in rows:
        unit = data.KPA_UNIT or units.get(kpa.unit_id) or 'NOS'
        add_role = role.name if role and data.role_mode in ('add', 'replace') else ''
        lib.save(db, request, user, lib.LibraryInput(
            DARPAN_DEPT_CODE=data.DARPAN_DEPT_CODE if data.DARPAN_DEPT_CODE is not None else (kpa.darpan_dept_code or ''),
            DARPAN_DEPT_NAME=data.DARPAN_DEPT_NAME if data.DARPAN_DEPT_NAME is not None else (kpa.darpan_dept_name or ''),
            KPA_CODE=kpa.code, KPA_NAME=kpa.name, KPA_UNIT=unit, Role=add_role,
            evidence_required=data.evidence_required, project_wise=data.project_wise, assign_to_pm=data.assign_to_pm,
            pm_scope=data.pm_scope, pm_projects=data.pm_projects), key=kpa.id, replace_role=data.role_mode == 'replace')
        if role and data.role_mode == 'remove':
            business = db.scalar(select(BusinessRole).where(BusinessRole.organization_id == user.organization_id, BusinessRole.code == 'SEC_' + role.id))
            mapping = db.scalar(select(RoleKpaMapping).where(RoleKpaMapping.role_id == business.id, RoleKpaMapping.kpa_id == kpa.id)) if business else None
            if mapping and mapping.is_active:
                perf.save_master(db, request, user, RoleKpaMapping, MappingInput(role_id=business.id, kpa_id=kpa.id, is_active=False, version=mapping.version), mapping.id)
        changed += 1
    from app.services.audit import record
    record(db, request, user, 'kpa.library_bulk_edited', user, new={'kpas': changed, 'changes': data.model_dump(exclude={'ids'}, exclude_none=True)})
    return ok({'updated': changed}, f'{changed} KPA(s) updated')


@router.post('/resync')
def resync_employees(request: Request, user=Depends(company_admin), db=Depends(get_db, scope="function")):
    """Admin: give every employee any KPA line their current roles (and projects) should have but do not.
    Only adds missing lines; existing lines, targets and actuals are untouched."""
    from sqlalchemy import func as f
    from app.models import EmployeeKpaPlan, User
    from app.services import performance as perf
    perf.lock(db, user)
    before = db.scalar(select(f.count()).select_from(EmployeeKpaPlan).where(EmployeeKpaPlan.organization_id == user.organization_id)) or 0
    accounts = set(db.scalars(select(User.id).where(User.organization_id == user.organization_id, User.is_active.is_(True), User.employee_id.is_not(None))))
    perf.run_deferred(db, request, user, {"all": True, "roles": set(), "accounts": accounts, "pm": True})
    after = db.scalar(select(f.count()).select_from(EmployeeKpaPlan).where(EmployeeKpaPlan.organization_id == user.organization_id)) or 0
    from app.services.audit import record
    record(db, request, user, 'kpa.employees_resynced', user, new={'lines_added': after - before})
    return ok({'added': after - before}, f'Employee KPAs refreshed: {after - before} missing KPA line(s) added')


@router.get('/reporting-officers')
def reporting_officers(role: str, user=Depends(administrator), db=Depends(get_db, scope="function")):
    from app.models import User, UserRole, Employee, ReportingRelationship
    from app.services.reporting import published_context
    selected = next((r for r in lib.roles(db,user) if r.name==role),None)
    if not selected:
        raise HTTPException(422,'Select a role from Role Creation')
    version,day = published_context(db,user)
    employees = db.scalars(select(Employee).join(User,User.employee_id==Employee.id).join(UserRole,UserRole.user_id==User.id).where(User.organization_id==user.organization_id,User.is_active.is_(True),UserRole.role_id==selected.id,Employee.deleted_at.is_(None)).order_by(Employee.full_name)).unique().all()
    managers = {}
    if version:
        managers = {r.employee_id:r.manager_id for r in db.scalars(select(ReportingRelationship).where(ReportingRelationship.structure_id==version.id,ReportingRelationship.is_primary.is_(True),ReportingRelationship.relationship_type=='REPORTING_OFFICER',ReportingRelationship.effective_from<=day, (ReportingRelationship.effective_to.is_(None)) | (ReportingRelationship.effective_to>=day)))}
    rows=[]
    for employee in employees:
        manager=db.get(Employee,managers.get(employee.id)) if managers.get(employee.id) else None
        rows.append({'employee':employee.full_name or employee.employee_number,'employee_number':employee.employee_number,'reporting_officer':manager.full_name if manager and manager.organization_id==user.organization_id else None,'officer_number':manager.employee_number if manager and manager.organization_id==user.organization_id else None})
    return ok({'published':bool(version),'employees':rows})


class AttachmentRequirementInput(lib.Input):
    evidence_required: bool
    version: int

@router.patch('/{key}/attachment-requirement')
def attachment_requirement(key: str, data: AttachmentRequirementInput, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")):
    from app.models import KpaDefinition
    from app.schemas.performance import KpaInput
    from app.services import performance as perf
    perf.lock(db,user)
    row = db.get(KpaDefinition,key)
    if not row or row.organization_id != user.organization_id:
        raise HTTPException(404,'KPA not found')
    if not row.is_active:
        raise HTTPException(409,'KPA was deleted or deactivated')
    if row.version != data.version:
        raise HTTPException(409,'KPA changed. Reload before saving.')
    values = {name:getattr(row,name) for name in KpaInput.model_fields if hasattr(row,name)}
    values.update(evidence_required=data.evidence_required,version=data.version)
    row = perf.save_master(db,request,user,KpaDefinition,KpaInput(**values),key)
    lib.sync_evidence_requirement(db,request,user,row)
    return ok({'id':row.id,'version':row.version,'evidence_required':row.evidence_required})


@router.delete('/{key}')
def delete_kpa(key: str, version: int, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")):
    lib.remove(db,request,user,key,version)
    return ok({'id':key,'deleted':True})


class BulkDeleteItem(lib.Input):
    id: str
    version: int | None = None


class BulkDeleteInput(lib.Input):
    items: list[BulkDeleteItem] = lib.Field(min_length=1)


@router.post('/bulk-delete')
def bulk_delete_kpas(data: BulkDeleteInput, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")):
    from app.models import KpaDefinition
    from app.services import performance as perf

    perf.lock(db, user)
    ids = [item.id for item in data.items]
    if len(set(ids)) != len(ids) or any(not isinstance(key, str) or not key for key in ids):
        raise HTTPException(422, 'Select distinct KPAs to delete')
    found = []
    for item in data.items:
        row = db.get(KpaDefinition, item.id)
        if not row or row.organization_id != user.organization_id:
            raise HTTPException(404, 'KPA not found')
        found.append(row)
    lib.purge_kpas(db, request, user, found)  # complete deletion with every linked record
    return ok({'deleted': len(found)})


from pydantic import BaseModel  # noqa: E402


class EvidenceFormatsInput(BaseModel):
    model_config = {"extra": "forbid"}
    extensions: list[str] | None = None  # None = use the company's KPA-evidence rule


@router.patch('/{key}/evidence-formats')
def kpa_evidence_formats(key: str, data: EvidenceFormatsInput, request: Request, user=Depends(administrator), db=Depends(get_db, scope="function")):
    """Accepted evidence formats for one KPA (within what the company permits)."""
    from fastapi import HTTPException
    from app.models import KpaDefinition, Organization
    from app.services import evidence_rules
    from app.services.audit import record
    kpa = db.get(KpaDefinition, key)
    if not kpa or kpa.organization_id != user.organization_id:
        raise HTTPException(404, 'KPA not found')
    if data.extensions is not None:
        values = sorted({e.strip().lower().lstrip('.') for e in data.extensions if e.strip()})
        if not values:
            raise HTTPException(422, 'Choose at least one format, or clear the KPA rule')
        if set(values) - evidence_rules.permitted(db.get(Organization, user.organization_id)):
            raise HTTPException(422, evidence_rules.NOT_PERMITTED)
    else:
        values = None
    old = kpa.evidence_extensions
    kpa.evidence_extensions = values
    kpa.updated_by = user.id
    db.flush()
    record(db, request, user, 'kpa.evidence_formats_changed', kpa, old={'extensions': old}, new={'extensions': values})
    return {'success': True, 'message': 'Success', 'data': {'id': kpa.id, 'evidence_extensions': values}}
