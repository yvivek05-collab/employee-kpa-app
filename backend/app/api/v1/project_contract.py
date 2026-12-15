from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal
from uuid import uuid4
from fastapi import APIRouter, Depends, Request, HTTPException
from pydantic import Field
from sqlalchemy import select
from app.schemas.foundation import Input
from app.schemas.modules import ProjectInput
from app.api.v1.auth import ok
from app.api.v1.performance import administrator
from app.db.session import get_db
from app.models import Project, ProjectCategory, ProjectStatus, OrganizationNode, Employee
from app.services import projects, performance
from app.services.audit import record
from app.services.foundation import version_check
from app.repositories.foundation import serialize

router=APIRouter(prefix='/performance/project-contracts',tags=['Project Master'])
CONTRACT_TYPES={'EPC':'Engineering, Procurement & Construction','BOM':'Build, Operate & Maintain','BOO':'Build, Own & Operate','COM':'Construct, Operate & Maintain'}
CAPEX_REQUIRED={'EPC'}
class ContractInput(Input):
    name:str=Field(min_length=2,max_length=160)
    contract_type:Literal['EPC','BOM','COM','BOO']
    contractor:str|None=Field(default=None,max_length=160)
    category:Literal['Capital','Revenue']
    lifecycle_status:Literal['Formulation','Tendering','Ongoing']|None=None
    plant_id:str|None=None
    department_id:str
    manager_id:str
    spoc_id:str|None=None
    loa_date:date|None=None
    actual_completion_date:date|None=None
    start_date:date|None=None
    schedule_count:int|None=Field(default=None,ge=1,le=1200)
    schedule_unit:Literal['Month','Week']|None=None
    eot_finish_date:date|None=None
    base_value:Decimal|None=Field(default=None,ge=0,max_digits=18,decimal_places=2)
    input_tax:Decimal|None=Field(default=None,ge=0,max_digits=18,decimal_places=2)
    version:int|None=None

def completion(start,count,unit):
    if unit=='Week': return start+timedelta(weeks=count)
    month=start.year*12+start.month-1+count
    year,m=divmod(month,12)
    return date(year,m+1,min(start.day,monthrange(year,m+1)[1]))

def status(row,day):
    finish=row.planned_completion_date
    if row.actual_completion_date and row.actual_completion_date<=day:return 'Completed'
    if getattr(row,'lifecycle_status',None):return row.lifecycle_status
    if not row.start_date:return 'Not Scheduled'
    if day<row.start_date:return 'Not Started'
    if not row.actual_completion_date and finish and day>finish:
        return 'Delayed <1 year' if (day-finish).days<365 else 'Delayed >1 year'
    return 'In Progress'

def present(db,user,row):
    result=serialize(row)
    category=db.get(ProjectCategory,row.category_id) if row.category_id else None
    result['category']=category.name if category else ''
    result['contract_type_name']=CONTRACT_TYPES.get(row.contract_type,'')
    result['capex_required']=row.contract_type in CAPEX_REQUIRED
    result['status']=status(row,performance.today(db,user))
    result['as_of']=str(performance.today(db,user))
    result['gross_cost']=str(row.base_value+row.input_tax) if row.base_value is not None and row.input_tax is not None else str(row.project_value) if row.project_value is not None else None
    dates=[d for d in [row.planned_completion_date,row.eot_finish_date] if d]
    result['effective_finish_date']=str(max(dates)) if dates else None
    return result

@router.get('')
def listing(user=Depends(administrator),db=Depends(get_db, scope="function")):
    from collections import defaultdict
    from app.models import PmContract, PmCorporateAmr, PmPlantAmr, PmProject
    from app.services.monitoring_progress import project_progress
    from app.services.monitoring_rules import fy_of

    rows = list(db.scalars(select(Project).where(Project.organization_id == user.organization_id,
        Project.is_active.is_(True)).order_by(Project.name)))
    ids = [row.id for row in rows]
    if not ids:
        return ok([])
    day = performance.today(db, user)
    progress = project_progress(db, fy_of(day), ids, day)
    monitoring = {m.project_id: m for m in db.scalars(select(PmProject).where(PmProject.project_id.in_(ids)))}
    from types import SimpleNamespace
    from app.api.v1.monitoring import approval_map, project_amr_category, settings_of
    approvals = approval_map(db, ids)
    threshold = float(settings_of(db, user.organization_id).amr_threshold)
    agencies = defaultdict(list)
    finishes = defaultdict(list)
    for c in db.scalars(select(PmContract).where(PmContract.project_id.in_(ids)).order_by(PmContract.contract_no, PmContract.id)):
        agency = c.contractor or c.executing_agency
        if agency:
            agencies[c.project_id].append(agency)
        if c.finish:
            finishes[c.project_id].append(c.finish)
    for model in (PmCorporateAmr, PmPlantAmr):
        for pid, agency in db.execute(select(model.project_id, model.executing_agency).where(model.project_id.in_(ids))):
            if agency and not agencies[pid]:
                agencies[pid].append(agency)
    result = []
    for row in rows:
        item = present(db, user, row)
        pm = monitoring.get(row.id)
        category_source = pm or SimpleNamespace(route="plant")
        item["amr_category"] = project_amr_category(row, category_source, approvals.get(row.id, {}), threshold)
        item['display_contractor'] = row.contractor or ', '.join(dict.fromkeys(agencies[row.id]))
        item['display_finish'] = row.planned_completion_date or max(finishes[row.id], default=None)
        item['display_completion'] = row.actual_completion_date or (pm.completed_on if pm else None)
        if item['display_completion'] and item['display_completion'] <= day:
            item['status'] = 'Completed'
        item['progress'] = 100 if item['status'] == 'Completed' else progress.get(row.id, {}).get('actual', pm.progress if pm else 0)
        result.append(item)
    return ok(result)

@router.post('')
@router.put('/{key}')
def save(data:ContractInput,request:Request,key:str|None=None,user=Depends(administrator),db=Depends(get_db, scope="function")):
    performance.lock(db,user)
    old=projects.scoped(db,Project,key,user) if key else None
    if old and not old.is_active:raise HTTPException(404,'Project not found')
    phase=data.lifecycle_status
    department=db.get(OrganizationNode,data.department_id)
    if not department or department.organization_id!=user.organization_id or department.kind!='department' or not department.is_active:
        raise HTTPException(422,'Choose an active project department')
    plant_id=data.plant_id or department.parent_id
    if not plant_id or department.parent_id!=plant_id:
        raise HTTPException(422,'Project department must belong to the selected plant')
    if phase:
        # SPOC, cost and contract details may be filled in later; whatever is entered is validated.
        for label,employee_id in [('Project manager',data.manager_id),('SPOC',data.spoc_id)]:
            if not employee_id and label=='SPOC':continue
            employee=db.get(Employee,employee_id)
            # The project manager can be any active employee of the company; the SPOC is from the project department.
            if not employee or employee.organization_id!=user.organization_id or employee.deleted_at or employee.status not in ('Active','Transferred') or (label=='SPOC' and employee.department_id!=data.department_id):
                raise HTTPException(422,f'{label} must be an active employee'+(' in the project department' if label=='SPOC' else ''))
    if phase is None and (not data.contractor or not data.loa_date or not data.start_date or not data.schedule_count or not data.schedule_unit):
        raise HTTPException(422,'Contract projects require contract agency, LOA date, effective date and schedule')
    if bool(data.start_date or data.schedule_count)!=bool(data.start_date and data.schedule_count and data.schedule_unit):
        raise HTTPException(422,'Enter the effective date together with the schedule')
    if data.contract_type in CAPEX_REQUIRED and (data.base_value is None or data.input_tax is None):
        raise HTTPException(422,f'CAPEX is required for {data.contract_type} ({CONTRACT_TYPES[data.contract_type]}) contracts: enter Base Value and Input Tax Credit (0 if none)')
    if (data.base_value is None)!=(data.input_tax is None):
        raise HTTPException(422,'Enter both base value and input tax credit')
    if data.actual_completion_date and (phase not in (None,'Ongoing') or not data.start_date):
        raise HTTPException(422,'Only an ongoing project can be completed')
    finish=None
    if data.start_date and data.schedule_count and data.schedule_unit:
        try: finish=completion(data.start_date,data.schedule_count,data.schedule_unit)
        except (ValueError,OverflowError):raise HTTPException(422,'Schedule completion date is outside the supported range')
    if data.eot_finish_date and (not data.start_date or data.eot_finish_date<data.start_date):raise HTTPException(422,'EOT finish cannot precede the effective contract date')
    if data.loa_date and data.start_date and data.loa_date>data.start_date:raise HTTPException(422,'LOA date cannot be after the effective contract date')
    if data.actual_completion_date and (data.actual_completion_date<data.start_date or data.actual_completion_date>performance.today(db,user)):
        raise HTTPException(422,'Actual completion must be between the effective contract date and today')
    gross=data.base_value+data.input_tax if data.base_value is not None and data.input_tax is not None else None
    if gross is not None and gross>=Decimal('10000000000000000'):raise HTTPException(422,'Gross cost exceeds the supported amount')
    category=db.scalar(select(ProjectCategory).where(ProjectCategory.organization_id==user.organization_id,ProjectCategory.code==data.category.upper()))
    if not category:
        category=ProjectCategory(organization_id=user.organization_id,code=data.category.upper(),name=data.category,created_by=user.id,updated_by=user.id);db.add(category);db.flush()
    state=db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id==user.organization_id,ProjectStatus.is_active.is_(True),ProjectStatus.is_closed.is_(bool(data.actual_completion_date))))
    if not state:raise HTTPException(422,'An active project status must be configured')
    values={field:getattr(old,field) for field in ProjectInput.model_fields if old is not None and hasattr(old,field)}
    values.update(code=old.code if old else 'PRJ_'+uuid4().hex[:16],name=data.name.strip(),contractor=data.contractor.strip() if data.contractor else None,category_id=category.id,status_id=state.id,actual_completion_date=data.actual_completion_date,plant_id=plant_id,department_id=data.department_id,manager_id=data.manager_id,start_date=data.start_date,planned_completion_date=finish,project_value=gross,contract_type=data.contract_type,version=data.version,reason='Update project contract' if old else 'Create project contract')
    row=projects.save_project(db,request,user,ProjectInput(**values),key)
    for field in ['loa_date','schedule_count','schedule_unit','eot_finish_date','base_value','input_tax']:setattr(row,field,getattr(data,field))
    row.lifecycle_status=phase
    row.spoc_id=data.spoc_id or None  # the form sends "" when no SPOC is chosen
    db.flush()
    from app.services.audit import record
    record(db,request,user,'project.contract_saved',row,new=present(db,user,row))
    return ok(present(db,user,row))


class CompletionInput(Input):
    actual_completion_date:date
    version:int

@router.post('/{key}/complete')
def confirm_complete(key:str,data:CompletionInput,request:Request,user=Depends(administrator),db=Depends(get_db, scope="function")):
    from app.core.permissions import scopes
    from app.services.foundation import version_check
    from app.services.audit import record
    if 'organization' not in scopes(user,'project.close'):raise HTTPException(403,'Closing projects requires project.close permission')
    performance.lock(db,user)
    row=projects.scoped(db,Project,key,user);version_check(row,data.version)
    if not row.is_active:raise HTTPException(404,'Project not found')
    if data.actual_completion_date>performance.today(db,user) or (row.start_date and data.actual_completion_date<row.start_date):
        raise HTTPException(422,'Completion must be between the contract start and today')
    closed=db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id==user.organization_id,ProjectStatus.is_active.is_(True),ProjectStatus.is_closed.is_(True)))
    if not closed:raise HTTPException(422,'Configure a completed project status first')
    from app.api.v1.monitoring import require_completion_certificate
    from app.models import PmProject
    require_completion_certificate(db,user,row,db.get(PmProject,key))
    before=serialize(row)
    row.actual_completion_date=data.actual_completion_date;row.status_id=closed.id;row.updated_by=user.id
    projects.sync_monitoring_completion(db, row)
    db.flush()
    from app.services import project_kpa
    project_kpa.safe_sync(db, request, user, {key})
    record(db,request,user,'project.completion_confirmed',row,old=before,new=serialize(row))
    return ok(present(db,user,row))


class DeleteInput(Input):
    version:int
    reason:str=Field(min_length=3,max_length=2000)


@router.delete('/{key}')
def delete_project(key:str,data:DeleteInput,request:Request,user=Depends(administrator),db=Depends(get_db, scope="function")):
    """Remove a project from active views while retaining linked history."""
    performance.lock(db,user)
    row=projects.scoped(db,Project,key,user)
    if not row.is_active:raise HTTPException(404,'Project not found')
    version_check(row,data.version)
    before=serialize(row)
    row.is_active=False
    row.updated_by=user.id
    db.flush()
    record(db,request,user,'project.contract_deleted',row,old=before,new={'is_active':False,'reason':data.reason.strip()})
    return ok({'id':row.id,'deleted':True})
