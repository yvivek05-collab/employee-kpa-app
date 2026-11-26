from sqlalchemy import select
from app.models import EmployeeKpaPlan, MonthlyPerformance
from test_performance import fixture_flow


def test_attachment_toggle_controls_submission(admin, db):
    _, _, _, kpa, _, plans, period = fixture_flow(admin)
    url = '/api/v1/performance/library/' + kpa['id'] + '/attachment-requirement'
    plan = plans[0]
    def payload():
        db.expire_all()
        row = db.scalar(select(MonthlyPerformance).where(MonthlyPerformance.plan_id==plan['id']))
        return {'rows':[{'plan_id':plan['id'],'period_id':period['id'],'value':'11','version':row.version,'reason':'Test attachment policy'}]}
    flow='/api/v1/performance/workflow/monthly/save'
    assert admin.post(flow,json=payload()).status_code==422
    changed=admin.patch(url,json={'version':kpa['version'],'evidence_required':False})
    assert changed.status_code==200,changed.text
    version=changed.json()['data']['version']
    db.expire_all()
    assert all(not p.evidence_required for p in db.scalars(select(EmployeeKpaPlan)))
    saved=admin.post(flow,json=payload())
    assert saved.status_code==200,saved.text
    assert saved.json()['data'][0]['workflow_status']=='Submitted'
    assert admin.patch(url,json={'version':kpa['version'],'evidence_required':True}).status_code==409
    enabled=admin.patch(url,json={'version':version,'evidence_required':True})
    assert enabled.status_code==200,enabled.text
    db.expire_all()
    assert all(p.evidence_required for p in db.scalars(select(EmployeeKpaPlan)))
    assert admin.post(flow,json=payload()).status_code==422
    listing=admin.get('/api/v1/performance/library').json()['data']
    assert next(r for r in listing if r['id']==kpa['id'])['evidence_required'] is True
