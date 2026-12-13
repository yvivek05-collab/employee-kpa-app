from datetime import date
from types import SimpleNamespace
from app.api.v1.project_contract import completion,status
from test_performance import post
from test_foundation import employee
from app.models import Project, AuditLog
from sqlalchemy import select
BASE='/api/v1/performance/project-contracts'

def test_schedule_and_status():
    assert completion(date(2024,1,31),1,'Month')==date(2024,2,29)
    assert completion(date(2025,1,31),1,'Month')==date(2025,2,28)
    assert completion(date(2025,12,30),2,'Week')==date(2026,1,13)
    row=SimpleNamespace(start_date=date(2026,1,1),planned_completion_date=date(2026,2,1),eot_finish_date=date(2026,3,1),actual_completion_date=None)
    assert status(row,date(2025,12,31))=='Not Started'
    assert status(row,date(2026,2,20))=='Delayed <1 year'
    assert status(row,date(2026,2,1))=='In Progress'
    assert status(row,date(2026,2,2))=='Delayed <1 year'
    assert status(row,date(2027,1,31))=='Delayed <1 year'
    assert status(row,date(2027,2,1))=='Delayed >1 year'
    assert status(row,date(2027,2,2))=='Delayed >1 year'
    row.actual_completion_date=date(2026,3,2)
    assert status(row,date(2026,3,2))=='Completed'
    assert status(row,date(2026,3,3))=='Completed'

def test_contract_save_edit_and_completion(admin, db):
    plant=post(admin,'/api/v1/organization-nodes',{'kind':'plant','code':'P1','name':'Plant One'})
    dept=post(admin,'/api/v1/organization-nodes',{'kind':'department','code':'D1','name':'Department One','parent_id':plant['id']})
    manager=post(admin,'/api/v1/employees',employee('PM01'))
    body=dict(contract_type='EPC',name='Capital expansion',contractor='Agency One',category='Capital',plant_id=plant['id'],department_id=dept['id'],manager_id=manager['id'],loa_date='2025-01-01',start_date='2025-01-31',schedule_count=1,schedule_unit='Month',eot_finish_date='2025-03-31',base_value='100.10',input_tax='18.02')
    result=post(admin,BASE,body)
    assert result['planned_completion_date']=='2025-02-28'
    assert result['gross_cost']=='118.12' and result['status']=='Delayed >1 year'
    assert result['effective_finish_date']=='2025-03-31'
    body.update(version=result['version'],schedule_unit='Week',schedule_count=2)
    response=admin.put(BASE+'/'+result['id'],json=body)
    assert response.status_code==200,response.text
    updated=response.json()['data']
    assert updated['planned_completion_date']=='2025-02-14' and updated['code']==result['code']
    assert admin.put(BASE+'/'+result['id'],json=body).status_code==409
    monitor_path = "/api/v1/monitoring/projects/" + result["id"]
    assert admin.get(monitor_path).json()["data"]["stageName"] == "Ongoing"
    done=post(admin,BASE+'/'+result['id']+'/complete',{'version':updated['version'],'actual_completion_date':'2025-04-01'})
    assert done['status']=='Completed'
    monitored = admin.get(monitor_path).json()["data"]
    assert monitored["stageName"] == "Completed"
    assert monitored["completedOn"] == "2025-04-01"
    body.update(version=done['version'],actual_completion_date='2025-05-01')
    edited=admin.put(BASE+'/'+result['id'],json=body)
    assert edited.status_code==200,edited.text
    assert edited.json()['data']['actual_completion_date']=='2025-05-01'
    assert edited.json()['data']['status']=='Completed'
    body['actual_completion_date']='2099-01-01'
    assert admin.post(BASE,json=body).status_code==422
    body['actual_completion_date']=None
    body['input_tax']='-1'
    assert admin.post(BASE,json=body).status_code==422
    assert admin.request('DELETE',BASE+'/'+result['id'],json={'version':result['version'],'reason':'Retired duplicate project'}).status_code==409
    removed=admin.request('DELETE',BASE+'/'+result['id'],json={'version':edited.json()['data']['version'],'reason':'Retired duplicate project'})
    assert removed.status_code==200,removed.text
    assert all(row['id']!=result['id'] for row in admin.get(BASE).json()['data'])
    assert db.get(Project,result['id']).is_active is False
    assert db.scalar(select(AuditLog).where(AuditLog.action=='project.contract_deleted',AuditLog.entity_id==result['id'])) is not None


def test_lifecycle_fields_and_department_people(admin):
    plant=post(admin,'/api/v1/organization-nodes',{'kind':'plant','code':'P2','name':'Plant Two'})
    dept=post(admin,'/api/v1/organization-nodes',{'kind':'department','code':'D2','name':'Department Two','parent_id':plant['id']})
    other=post(admin,'/api/v1/organization-nodes',{'kind':'department','code':'D3','name':'Department Three','parent_id':plant['id']})
    manager=post(admin,'/api/v1/employees',employee('PM02',plant_id=plant['id'],department_id=dept['id']))
    spoc=post(admin,'/api/v1/employees',employee('SP02',plant_id=plant['id'],department_id=dept['id']))
    outsider=post(admin,'/api/v1/employees',employee('OUT02',plant_id=plant['id'],department_id=other['id']))
    body=dict(contract_type='COM',name='Lifecycle project',category='Capital',lifecycle_status='Formulation',department_id=dept['id'],manager_id=manager['id'],spoc_id=spoc['id'],base_value='100.10',input_tax='18.02')
    created=post(admin,BASE,body)
    assert created['status']=='Formulation' and created['gross_cost']=='118.12'
    assert created['planned_completion_date'] is None and created['spoc_id']==spoc['id']
    body.update(version=created['version'],lifecycle_status='Tendering',base_value=None,input_tax=None)
    tender=admin.put(BASE+'/'+created['id'],json=body)
    assert tender.status_code==200,tender.text
    assert tender.json()['data']['status']=='Tendering' and tender.json()['data']['gross_cost'] is None
    body.update(version=tender.json()['data']['version'],lifecycle_status='Ongoing',contractor='Agency Two',loa_date='2025-01-01',start_date='2025-01-31',schedule_count=1,schedule_unit='Month',base_value='200.00',input_tax='36.00')
    ongoing=admin.put(BASE+'/'+created['id'],json=body)
    assert ongoing.status_code==200,ongoing.text
    assert ongoing.json()['data']['status']=='Ongoing' and ongoing.json()['data']['planned_completion_date']=='2025-02-28'
    # Project manager: any active employee (other departments allowed); SPOC stays in the project department.
    other=dict(body,name=body['name']+' (other manager)',manager_id=outsider['id'])
    other.pop('version',None)
    assert admin.post(BASE,json=other).status_code==200
    invalid=admin.post(BASE,json=dict(other,name=body['name']+' (other spoc)',manager_id=manager['id'],spoc_id=outsider['id']))
    assert invalid.status_code==422 and 'project department' in invalid.text
    body['manager_id']=manager['id']
    # Contract details, cost and SPOC can be completed later; partial schedules are still refused.
    minimal=admin.post(BASE,json=dict(contract_type='COM',name='Minimal project',category='Capital',lifecycle_status='Ongoing',department_id=dept['id'],manager_id=manager['id'],spoc_id=''))
    assert minimal.status_code==200,minimal.text
    assert minimal.json()['data']['status']=='Ongoing' and minimal.json()['data']['gross_cost'] is None
    body['start_date']=None
    assert admin.post(BASE,json=body).status_code==422


def test_contract_type_and_capex_rules(admin, db):
    """EPC and BOM need CAPEX; COM does not. Existing projects keep their values."""
    plant=post(admin,'/api/v1/organization-nodes',{'kind':'plant','code':'PC','name':'Plant Capex'})
    dept=post(admin,'/api/v1/organization-nodes',{'kind':'department','code':'DC','name':'Department Capex','parent_id':plant['id']})
    manager=post(admin,'/api/v1/employees',employee('PMC1',plant_id=plant['id'],department_id=dept['id']))
    base=dict(name='Type check',category='Capital',lifecycle_status='Formulation',department_id=dept['id'],manager_id=manager['id'])
    assert admin.post(BASE,json=base).status_code==422  # contract type is mandatory
    assert admin.post(BASE,json=dict(base,contract_type='XYZ')).status_code==422
    for kind in ['EPC','BOM']:
        refused=admin.post(BASE,json=dict(base,contract_type=kind))
        assert refused.status_code==422 and 'CAPEX' in refused.json()['message']
        saved=post(admin,BASE,dict(base,name='Type '+kind,contract_type=kind,base_value='500.00',input_tax='0'))
        assert saved['contract_type']==kind and saved['capex_required'] and float(saved['gross_cost'])==500
    com=post(admin,BASE,dict(base,name='Type COM',contract_type='COM'))
    assert com['contract_type']=='COM' and com['gross_cost'] is None and not com['capex_required']
    # Switching COM to EPC without CAPEX is refused; adding CAPEX makes it valid.
    assert admin.put(BASE+'/'+com['id'],json=dict(base,name='Type COM',contract_type='EPC',version=com['version'])).status_code==422
    switched=admin.put(BASE+'/'+com['id'],json=dict(base,name='Type COM',contract_type='EPC',base_value='10',input_tax='1',version=com['version']))
    assert switched.status_code==200 and float(switched.json()['data']['gross_cost'])==11
    # A project from before contract types keeps its stored CAPEX and an empty type.
    legacy=db.get(Project,switched.json()['data']['id']); legacy.contract_type=None; db.commit()
    listed=next(r for r in admin.get(BASE).json()['data'] if r['id']==legacy.id)
    assert listed['contract_type'] is None and float(listed['gross_cost'])==11
    # The database refuses EPC without CAPEX even outside the API.
    import pytest
    from sqlalchemy.exc import IntegrityError
    legacy.contract_type='EPC'; legacy.project_value=None
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
def test_monitoring_edit_records_shared_completion_date(admin, db):
    path = "/api/v1/monitoring/projects"
    manager = post(admin, "/api/v1/employees", employee("EDPM1"))
    project = post(admin, path + "/quick", {"pm": manager["id"], "name": "Completion date test", "start": "2025-01-01"})
    result = admin.put(path + "/" + project["id"], json={
        "pm": manager["id"], "name": project["name"], "actual_completion_date": "2025-04-12", "version": project["version"],
    })
    assert result.status_code == 200, result.text
    assert result.json()["data"]["completedOn"] == "2025-04-12"
    assert result.json()["data"]["stageName"] == "Completed"
    db.expire_all()
    master = db.get(Project, project["id"])
    assert master.actual_completion_date == date(2025, 4, 12)
    assert status(master, date(2025, 4, 12)) == "Completed"


def test_monitoring_edit_plant_project_without_manager(admin, db):
    path = "/api/v1/monitoring/projects"
    project = post(admin, path + "/quick", {"name": "Plant project without manager", "cost": 10})
    response = admin.put(path + "/" + project["id"], json={"name": project["name"], "cost": 10, "pm": None, "version": project["version"]})
    assert response.status_code == 200, response.text
    assert response.json()["data"]["pm"] is None
    # A corporate project still requires a Project Manager.
    saved = response.json()["data"]
    response = admin.put(path + "/" + project["id"], json={"name": project["name"], "cost": 40, "pm": None, "version": saved["version"]})
    assert response.status_code == 422
