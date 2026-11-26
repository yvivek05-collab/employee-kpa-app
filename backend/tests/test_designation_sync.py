from datetime import datetime, timezone
from sqlalchemy import select
from app.models import AuditLog
from test_performance import post
from test_foundation import employee
from test_employee_hierarchy import save

def instant(value):
    # Compare moments, not wall-clock text: PostgreSQL returns its session zone (e.g. +05:30);
    # SQLite returns naive UTC.
    parsed=datetime.fromisoformat(value)
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)

def test_designation_change_updates_live_chart_and_timestamp(admin,db):
    first=post(admin,'/api/v1/organization-nodes',{'kind':'designation','code':'ENG1','name':'Engineer'})
    second=post(admin,'/api/v1/organization-nodes',{'kind':'designation','code':'MGR1','name':'Manager'})
    e=post(admin,'/api/v1/employees',employee('DES01',designation_id=first['id']))
    chart=post(admin,'/api/v1/performance/structures',{'effective_from':'2026-01-01','reason':'Create test chart','head_employee_id':e['id']})
    url='/api/v1/performance/structures/'+chart['id']+'/hierarchy'
    old=admin.get(url).json()['data']
    assert old['people'][0]['designation_id']==first['id']
    payload={'employee_number':e['employee_number'],'designation_id':second['id'],'version':e['version']}
    response=admin.put('/api/v1/employees/'+e['id'],json=payload)
    assert response.status_code==200,response.text
    changed=response.json()['data'];stamp=changed['designation_changed_at'];assert stamp
    current=admin.get(url).json()['data']['people'][0]
    assert current['designation_id']==second['id'] and current['position']=='Manager'
    assert instant(current['designation_changed_at'])==instant(stamp)
    historical=admin.get(url+'?as_of=2026-01-01').json()['data']['people'][0]
    assert historical['designation_id']==first['id']
    logs=list(db.scalars(select(AuditLog).where(AuditLog.entity_id==e['id'],AuditLog.action=='employee.designation_changed')))
    assert len(logs)==1 and logs[0].old_value['designation']=='Engineer' and logs[0].new_value['designation']=='Manager'
    response=admin.put('/api/v1/employees/'+e['id'],json={'employee_number':e['employee_number'],'mobile':'9999999999','version':changed['version']})
    assert response.status_code==200,response.text
    assert instant(response.json()['data']['designation_changed_at'])==instant(stamp)

