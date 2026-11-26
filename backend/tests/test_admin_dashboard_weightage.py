from test_foundation import employee
from datetime import date


def test_admin_dashboard_and_weightage_master(admin):
    dashboard = admin.get('/api/v1/performance/workflow/admin/dashboard')
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()['data']['employees'] == 0
    created = admin.post('/api/v1/employees', json=employee('WEIGHT01'))
    assert created.status_code == 201, created.text
    employee_id = created.json()['data']['id']
    role = next(row for row in admin.get('/api/v1/roles').json()['data'] if row['name'] == 'Employee')
    account = admin.post('/api/v1/accounts', json={'employee_id': employee_id, 'password': 'TestPassword!123', 'role_id': role['id'], 'scope': 'self'})
    assert account.status_code == 201, account.text
    for number in (1, 2):
        saved = admin.post('/api/v1/performance/library', json={
            'DARPAN_DEPT_CODE': 'TEST', 'DARPAN_DEPT_NAME': 'Test',
            'KPA_CODE': f'WEIGHT{number}', 'KPA_NAME': f'Weighted KPA {number}',
            'KPA_UNIT': 'NOS', 'Role': 'Employee',
        })
        assert saved.status_code == 200, saved.text
    year = date.today().year
    cycle = admin.post('/api/v1/appraisal-cycles', json={'name': 'Weightage Test', 'start_date': f'{year}-01-01', 'end_date': f'{year}-12-31'})
    assert cycle.status_code == 201, cycle.text
    cycle_id = cycle.json()['data']['id']
    plans = admin.get(f'/api/v1/performance/plans?employee_id={employee_id}&cycle_id={cycle_id}').json()['data']['items']
    assert len(plans) == 2
    payload = {'employee_id': employee_id, 'cycle_id': cycle_id,
               'rows': [{'plan_id': plan['id'], 'weightage': '50'} for plan in plans]}
    saved = admin.post('/api/v1/performance/workflow/weightages', json=payload)
    assert saved.status_code == 200, saved.text
    invalid = admin.post('/api/v1/performance/workflow/weightages', json={**payload,
        'rows': [payload['rows'][0], {**payload['rows'][1], 'weightage': '40'}]})
    assert invalid.status_code == 422
    after = admin.get(f'/api/v1/performance/plans?employee_id={employee_id}&cycle_id={cycle_id}').json()['data']['items']
    assert {row['weightage'] for row in after} == {'50'}
    dashboard = admin.get('/api/v1/performance/workflow/admin/dashboard').json()['data']
    assert dashboard['employees'] == 1 and dashboard['kpas'] == 2
