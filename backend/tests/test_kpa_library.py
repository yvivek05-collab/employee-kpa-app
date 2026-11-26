import io
from openpyxl import load_workbook, Workbook
from sqlalchemy import select,func
from app.models import EmployeeKpaPlan,KpaDefinition,MeasurementUnit
from test_performance import post,employee_login
from test_foundation import employee

def entry():
    return {'DARPAN_DEPT_CODE':'PROJ','DARPAN_DEPT_NAME':'Projects','KPA_CODE':'DARP001','KPA_NAME':'Milestones completed','KPA_UNIT':'NOS','Role':'Employee'}

def test_library_manual_save_and_future_account_assignment(admin,db):
    row=entry()
    result=admin.post('/api/v1/performance/library',json=row)
    assert result.status_code==200,result.text
    items=admin.get('/api/v1/performance/library').json()['data']
    assert items[0]['DARPAN_DEPT_CODE']=='PROJ' and items[0]['Role']=='Employee'
    e=post(admin,'/api/v1/employees',employee('LIB001'))
    employee_login(admin,e)
    plans=list(db.scalars(select(EmployeeKpaPlan).where(EmployeeKpaPlan.employee_id==e['id'])))
    assert len(plans)==1 and plans[0].kpa_code=='DARP001'
    assert admin.get('/api/v1/performance/library').status_code==403


def test_library_lists_shared_kpa_once_with_all_assigned_roles(admin,db):
    first = entry()
    other_role = post(admin,'/api/v1/performance/workflow/security/roles',{'name':'Test role'})['name']
    assert admin.post('/api/v1/performance/library',json=first).status_code == 200
    assert admin.post('/api/v1/performance/library',json={**first,'Role':other_role}).status_code == 200
    rows = [row for row in admin.get('/api/v1/performance/library').json()['data'] if row['KPA_CODE'] == first['KPA_CODE']]
    assert len(rows) == 1
    assert rows[0]['roles'] == sorted([first['Role'],other_role],key=str.casefold)
    assert rows[0]['Role'] == ', '.join(rows[0]['roles'])
    assert db.scalar(select(func.count()).select_from(KpaDefinition)) == 1


def test_bulk_delete_is_atomic_and_hides_selected_kpas(admin):
    base='/api/v1/performance/library'
    for code in ('BULK001','BULK002'):
        assert admin.post(base,json={**entry(),'KPA_CODE':code}).status_code==200
    rows={row['KPA_CODE']:row for row in admin.get(base).json()['data']}
    items=[{'id':rows[code]['id'],'version':rows[code]['version']} for code in ('BULK001','BULK002')]
    invalid=[items[0],{'id':'missing-kpa'}]
    assert admin.post(base+'/bulk-delete',json={'items':invalid}).status_code==404
    assert len(admin.get(base).json()['data'])==2
    stale=[items[0],{**items[1],'version':items[1]['version']+1}]
    removed=admin.post(base+'/bulk-delete',json={'items':stale})
    assert removed.status_code==200,removed.text
    assert removed.json()['data']['deleted']==2
    assert admin.get(base).json()['data']==[]


def test_bulk_delete_large_selection(admin):
    base='/api/v1/performance/library'
    for number in range(261):
        response=admin.post(base,json={**entry(),'KPA_CODE':f'BULK{number:04d}'})
        assert response.status_code==200,response.text
    rows=admin.get(base).json()['data']
    assert len(rows)==261
    response=admin.post(base+'/bulk-delete',json={'items':[{'id':row['id'],'version':row['version']} for row in rows]})
    assert response.status_code==200,response.text
    assert response.json()['data']['deleted']==261
    assert admin.get(base).json()['data']==[]

def test_library_import_preview_confirm_and_existing_role_user(admin,db):
    e=post(admin,'/api/v1/employees',employee('LIB002'))
    role=next(r for r in admin.get('/api/v1/roles').json()['data'] if r['name']=='Employee')
    post(admin,'/api/v1/accounts',{'employee_id':e['id'],'password':'TestPassword!123','role_id':role['id'],'scope':'self'})
    headers=list(entry())
    book=load_workbook(io.BytesIO(admin.get('/api/v1/performance/library/template').content))
    assert [c.value for c in book.active[1]]==headers
    book.active.append(list(entry().values()));stream=io.BytesIO();book.save(stream)
    body=stream.getvalue();url='/api/v1/performance/library/import/'
    preview=admin.post(url+'preview?filename=library.xlsx',content=body)
    assert preview.status_code==200,preview.text
    data=preview.json()['data'];assert not data['errors'],data
    assert db.scalar(select(func.count()).select_from(KpaDefinition))==0
    saved=admin.post(url+'confirm?filename=library.xlsx',content=body,headers={'X-Import-Preview':data['token']})
    assert saved.status_code==200,saved.text
    assert db.scalar(select(func.count()).select_from(EmployeeKpaPlan))==1
    # Re-saving does not duplicate plans or employee history.
    assert admin.post('/api/v1/performance/library',json=entry()).status_code==200
    assert db.scalar(select(func.count()).select_from(EmployeeKpaPlan))==1
    invalid=entry();invalid['Role']='Missing Role'
    assert admin.post('/api/v1/performance/library',json=invalid).status_code==422


def test_upload_accepts_unit_text_and_rejects_duplicate_code(admin,db):
    row={**entry(),'KPA_UNIT':'% of total'}
    book=load_workbook(io.BytesIO(admin.get('/api/v1/performance/library/template').content))
    book.active.append(list(row.values()))
    stream=io.BytesIO();book.save(stream)
    body=stream.getvalue();url='/api/v1/performance/library/import/'
    preview=admin.post(url+'preview?filename=library.xlsx',content=body)
    assert preview.status_code==200 and preview.json()['data']['errors']==[]
    assert db.scalar(select(func.count()).select_from(MeasurementUnit).where(MeasurementUnit.name=='% of total'))==0
    saved=admin.post(url+'confirm?filename=library.xlsx',content=body,headers={'X-Import-Preview':preview.json()['data']['token']})
    assert saved.status_code==200,saved.text
    listed=admin.get('/api/v1/performance/library').json()['data']
    assert listed[0]['KPA_UNIT']=='% of total'
    book.active.append(list({**row,'KPA_CODE':'darp001'}.values()))
    stream=io.BytesIO();book.save(stream)
    duplicate=admin.post(url+'preview?filename=library.xlsx',content=stream.getvalue()).json()['data']
    assert len(duplicate['errors'])==1 and 'Duplicate KPA_CODE' in duplicate['errors'][0]['message']
    assert duplicate['token'] is None


def test_upload_with_blank_top_row_and_roles_assigned_later(admin,db):
    """DARPAN exports start with a blank row and leave Role empty until roles are decided."""
    book=Workbook();sheet=book.active
    sheet.append([None]*6);sheet.append(['DARPAN_DEPT_CODE','DARPAN_DEPT_NAME','KPA_CODE','KPA_NAME','KPA_UNIT','Role'])
    sheet.append([224,'Projects',5000082,'Manpower Training Coverage (Overall)','%',None])
    sheet.append([224,'Projects',5006389,'Emission-reduction projects delivered','Count / %',None])
    stream=io.BytesIO();book.save(stream);body=stream.getvalue();url='/api/v1/performance/library/import/'
    preview=admin.post(url+'preview?filename=DAP.xlsx',content=body).json()['data']
    assert preview['errors']==[] and len(preview['rows'])==2,preview
    saved=admin.post(url+'confirm?filename=DAP.xlsx',content=body,headers={'X-Import-Preview':preview['token']})
    assert saved.status_code==200,saved.text
    listed={r['KPA_CODE']:r for r in admin.get('/api/v1/performance/library').json()['data']}
    assert listed['5000082']['Role']=='' and listed['5000082']['KPA_UNIT']=='PERCENT'  # matched to the standard % unit
    assert listed['5006389']['KPA_UNIT']=='Count / %'
    assert db.scalar(select(func.count()).select_from(EmployeeKpaPlan))==0
    # Assigning the role later through Modify gives the KPA to that role's employees.
    kpa=listed['5000082']
    edited=admin.post('/api/v1/performance/library/edit',json={'id':kpa['id'],'version':kpa['version'],'KPA_NAME':kpa['KPA_NAME'],'Role':'Employee'})
    assert edited.status_code==200,edited.text
    listed={r['KPA_CODE']:r for r in admin.get('/api/v1/performance/library').json()['data']}
    assert listed['5000082']['Role']=='Employee' and listed['5006389']['Role']==''


def test_deleted_kpa_code_is_reused_as_typed(admin):
    base='/api/v1/performance/library'
    first=post(admin,base,entry())
    assert first['code']=='DARP001'
    assert admin.post(base+'/bulk-delete',json={'items':[{'id':first['id']}]}).status_code==200
    second=post(admin,base,entry())
    assert second['code']=='DARP001' and second['id']!=first['id']  # no "-1" (2026-11-20)
    assert [row['KPA_CODE'] for row in admin.get(base).json()['data']]==['DARP001']
    assert admin.post(base+'/bulk-delete',json={'items':[{'id':second['id']}]}).status_code==200
    book=load_workbook(io.BytesIO(admin.get(base+'/template').content))
    book.active.append(list(entry().values()))
    stream=io.BytesIO();book.save(stream)
    body=stream.getvalue();url=base+'/import/'
    preview=admin.post(url+'preview?filename=library.xlsx',content=body).json()['data']
    assert preview['errors']==[]
    imported=admin.post(url+'confirm?filename=library.xlsx',content=body,headers={'X-Import-Preview':preview['token']})
    assert imported.status_code==200,imported.text
    assert [row['KPA_CODE'] for row in admin.get(base).json()['data']]==['DARP001']


def test_legacy_deleted_kpa_is_purged_on_readd(admin, db):
    """A KPA soft-deleted by an older version keeps no hold on its code."""
    from app.models import KpaDefinition
    base='/api/v1/performance/library'
    first=post(admin,base,entry())
    row=db.get(KpaDefinition,first['id']); row.is_active=False; db.commit()
    second=post(admin,base,entry())
    assert second['code']=='DARP001'
    db.expire_all()
    assert db.get(KpaDefinition,first['id']) is None


def test_personal_feed_requires_current_role_and_project(admin, db):
    from datetime import date, timedelta
    from starlette.requests import Request
    from app.models import User, UserRole, Role, Project, ProjectStatus, ProjectRole, ProjectAssignment, AppraisalCycle
    from app.services.kpa_library import personal_plans
    e = post(admin, '/api/v1/employees', employee('PERSONAL01'))
    other = post(admin, '/api/v1/employees', employee('PERSONAL02'))
    role = next(r for r in admin.get('/api/v1/roles').json()['data'] if r['name']=='Employee')
    for emp in [e, other]:
        post(admin, '/api/v1/accounts', {'employee_id':emp['id'],'password':'TestPassword!123','role_id':role['id'],'scope':'self'})
    assert admin.post('/api/v1/performance/library',json=entry()).status_code == 200
    user = db.scalar(select(User).where(User.employee_id==e['id']))
    org = user.organization_id
    day = date.today()
    cycle = AppraisalCycle(organization_id=org,name='Personal',start_date=day.replace(day=1),end_date=day+timedelta(days=60))
    db.add(cycle)
    status = db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id==org))
    project_role = ProjectRole(organization_id=org, code='SEC_personal-test', name='Personal test role')
    db.add(project_role); db.flush()
    project = Project(organization_id=org,code='MINE',name='My project',status_id=status.id)
    unrelated = Project(organization_id=org,code='OTHER',name='Other project',status_id=status.id)
    db.add_all([project,unrelated]);db.flush()
    assignment = ProjectAssignment(organization_id=org,employee_id=user.employee_id,project_id=project.id,role_id=project_role.id,effective_from=day)
    db.add(assignment);db.flush()
    request = Request({'type':'http','headers':[], 'client':('127.0.0.1',1234)})
    request.state.request_id = 'personal-kpa-test'
    # A general KPA appears once, not copied into the project.
    rows = personal_plans(db,request,user,cycle)
    assert len(rows)==1 and rows[0]['project_id'] is None
    # Marked project-wise, it appears once per assigned project, named after the project.
    from app.models import KpaDefinition, EmployeeKpaPlan
    kpa = db.scalar(select(KpaDefinition).where(KpaDefinition.organization_id==org))
    kpa.project_wise = True; db.flush()
    rows = personal_plans(db,request,user,cycle)
    assert len(rows)==1 and rows[0]['project_id']==project.id
    names = set(db.scalars(select(EmployeeKpaPlan.kpa_name).where(EmployeeKpaPlan.employee_id==user.employee_id)))
    assert kpa.name + ' (My project)' in names
    # A second project gives a second, separate line for the same KPA.
    second = ProjectAssignment(organization_id=org,employee_id=user.employee_id,project_id=unrelated.id,role_id=project_role.id,effective_from=day)
    db.add(second);db.flush()
    rows = personal_plans(db,request,user,cycle)
    assert sorted(r['project_id'] for r in rows) == sorted([project.id, unrelated.id])
    names = set(db.scalars(select(EmployeeKpaPlan.kpa_name).where(EmployeeKpaPlan.employee_id==user.employee_id)))
    assert {kpa.name + ' (My project)', kpa.name + ' (Other project)'} <= names
    second.status='Closed';db.flush()
    assert all(r['employee_id']==user.employee_id for r in rows)
    # Ending project access removes that project's KPAs; with no project the project-wise KPA is hidden.
    assignment.status='Closed';db.flush()
    assert personal_plans(db,request,user,cycle)==[]
    kpa.project_wise = False; db.flush()
    # Removing the security role hides historical snapshots from the personal feed.
    grant=db.scalar(select(UserRole).where(UserRole.user_id==user.id,UserRole.role_id==role['id']))
    db.delete(grant);db.flush()
    assert personal_plans(db,request,user,cycle)==[]
    administrator=db.scalar(select(User).where(User.employee_id.is_(None)))
    assert personal_plans(db,request,administrator,cycle)==[]



def test_simple_editor_preserves_metadata(admin, db):
    saved=post(admin,'/api/v1/performance/library',entry())
    result=admin.post('/api/v1/performance/library/edit',json={'id':saved['id'],'version':saved['version'],'KPA_NAME':'Updated milestones','Role':'Employee'})
    assert result.status_code==200,result.text
    row=db.get(KpaDefinition,saved['id']);db.refresh(row)
    assert row.code=='DARP001' and row.darpan_dept_code=='PROJ' and row.name=='Updated milestones'
    new=admin.post('/api/v1/performance/library/edit',json={'KPA_NAME':'New output','Role':'Employee'})
    assert new.status_code==200,new.text
    officers=admin.get('/api/v1/performance/library/reporting-officers?role=Employee')
    assert officers.status_code==200 and officers.json()['data']['employees']==[]


def test_modify_replaces_role_and_sets_project_wise(admin, db):
    post(admin, '/api/v1/performance/workflow/security/roles', {'name': 'Planning Engineer'})
    saved = post(admin, '/api/v1/performance/library', entry())
    assert admin.get('/api/v1/performance/library').json()['data'][0]['roles'] == ['Employee']
    result = admin.post('/api/v1/performance/library/edit', json={'id': saved['id'], 'version': saved['version'], 'KPA_NAME': '% achievement of annual capex plan', 'KPA_CODE': 'CAPEX01', 'KPA_UNIT': 'PERCENT', 'Role': 'Planning Engineer', 'project_wise': True})
    assert result.status_code == 200, result.text
    row = admin.get('/api/v1/performance/library').json()['data'][0]
    assert row['roles'] == ['Planning Engineer'] and row['project_wise'] is True
    assert row['KPA_CODE'] == 'CAPEX01' and row['KPA_NAME'] == '% achievement of annual capex plan' and row['KPA_UNIT'] == 'PERCENT'
