from sqlalchemy import select
from app.models import EmployeeKpaPlan, RoleKpaMapping, MonthlyPerformance
from test_performance import fixture_flow, employee_login


def test_modify_delete_propagates(admin,db):
    _,_,_,kpa,_,plans,period=fixture_flow(admin)
    edited=admin.post('/api/v1/performance/library/edit',json={'id':kpa['id'],'version':kpa['version'],'KPA_NAME':'Updated output','Role':'Employee'})
    assert edited.status_code==200,edited.text
    version=edited.json()['data']['version']
    db.expire_all()
    assert all(p.kpa_name=='Updated output' for p in db.scalars(select(EmployeeKpaPlan)))
    url='/api/v1/performance/library/'+kpa['id']
    assert admin.delete(url,params={'version':kpa['version']}).status_code==409
    row=db.scalar(select(MonthlyPerformance).where(MonthlyPerformance.plan_id==plans[0]['id']))
    assert row is not None
    monthly_version=row.version
    deleted=admin.delete(url,params={'version':version})
    assert deleted.status_code==200,deleted.text
    db.expire_all()
    # Complete deletion (2026-11-20): the KPA and everything linked to it are gone.
    from app.models import KpaDefinition, AuditLog
    assert db.get(KpaDefinition,kpa['id']) is None
    assert db.scalar(select(RoleKpaMapping).where(RoleKpaMapping.kpa_id==kpa['id'])) is None
    assert db.scalar(select(EmployeeKpaPlan).where(EmployeeKpaPlan.kpa_id==kpa['id'])) is None
    assert db.scalar(select(MonthlyPerformance).where(MonthlyPerformance.plan_id==plans[0]['id'])) is None
    assert db.scalar(select(AuditLog).where(AuditLog.action=='kpa.library.deleted')) is not None
    assert not any(r['id']==kpa['id'] for r in admin.get('/api/v1/performance/library').json()['data'])
    result=admin.post('/api/v1/performance/workflow/monthly/save',json={'rows':[{'plan_id':plans[0]['id'],'period_id':period['id'],'value':'11','version':monthly_version,'reason':'Attempt after delete'}]})
    assert result.status_code in (404,409,422),result.text


def test_employee_cannot_modify_or_delete(admin):
    employee,_,_,kpa,_,_,_=fixture_flow(admin)
    employee_login(admin,employee)
    assert admin.delete('/api/v1/performance/library/'+kpa['id'],params={'version':kpa['version']}).status_code==403
    assert admin.post('/api/v1/performance/library/edit',json={'id':kpa['id'],'version':kpa['version'],'KPA_NAME':'Forbidden change','Role':'Employee'}).status_code==403

def test_all_library_fields_edit_same_record(admin,db):
    from app.models import KpaDefinition
    _,_,_,kpa,_,_,_=fixture_flow(admin)
    unit=admin.post('/api/v1/performance/units',json={'code':'COUNTX','name':'Updated count','value_type':'Number','aggregation':'Sum'})
    assert unit.status_code in (200,201),unit.text
    payload={'id':kpa['id'],'version':kpa['version'],'DARPAN_DEPT_CODE':'PRJ','DARPAN_DEPT_NAME':'Projects','KPA_CODE':'NEW_CODE','KPA_NAME':'New name','KPA_UNIT':'COUNTX','Role':'Employee'}
    result=admin.post('/api/v1/performance/library/edit',json=payload)
    assert result.status_code==200,result.text
    assert result.json()['data']['id']==kpa['id']
    db.expire_all()
    record=db.get(KpaDefinition,kpa['id'])
    assert (record.code,record.darpan_dept_code,record.darpan_dept_name)==('NEW_CODE','PRJ','Projects')
    assert all((p.kpa_code,p.kpa_name,p.unit_name)==('NEW_CODE','New name','Updated count') for p in db.scalars(select(EmployeeKpaPlan)))
    assert admin.post('/api/v1/performance/library/edit',json=payload).status_code==409
    version=result.json()['data']['version']
    # Free-text units are accepted and stored as custom units (see test_kpa_library).
    custom=admin.post('/api/v1/performance/library/edit',json={**payload,'version':version,'KPA_UNIT':'UNKNOWN'})
    assert custom.status_code==200,custom.text
    version=custom.json()['data']['version']
    other=admin.post('/api/v1/performance/directory',json={'code':'TAKEN','name':'Other KPA','unit_id':kpa['unit_id']})
    assert other.status_code in (200,201),other.text
    conflict=admin.post('/api/v1/performance/library/edit',json={**payload,'version':version,'KPA_CODE':'TAKEN'})
    assert conflict.status_code==409,conflict.text
