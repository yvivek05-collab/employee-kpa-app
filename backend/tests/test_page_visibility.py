from test_foundation import employee


def test_admin_controls_dashboard_and_report_access(admin, client):
    created = admin.post('/api/v1/employees', json=employee('VISIBILITY01'))
    assert created.status_code == 201, created.text
    employee_id = created.json()['data']['id']
    role = next(r for r in admin.get('/api/v1/roles').json()['data'] if r['name'] == 'Employee')
    account = admin.post('/api/v1/accounts', json={
        'employee_id': employee_id, 'password': 'TestPassword!123',
        'role_id': role['id'], 'scope': 'self',
    })
    assert account.status_code == 201, account.text
    account_id = account.json()['data']['id']
    updated = admin.put(f'/api/v1/performance/workflow/security/accounts/{account_id}/page-visibility', json={
        'show_dashboard': False, 'show_reports': False,
    })
    assert updated.status_code == 200, updated.text
    login = client.post('/api/v1/auth/login', json={
        'identifier': 'VISIBILITY01', 'password': 'TestPassword!123',
    })
    assert login.status_code == 200, login.text
    client.headers['Authorization'] = 'Bearer ' + login.json()['data']['access_token']
    me = client.get('/api/v1/auth/me').json()['data']
    assert not me['show_dashboard'] and not me['show_reports']
    assert client.get('/api/v1/performance/workflow/dashboard').status_code == 403
    assert client.get('/api/v1/performance/workflow/monthly?mode=reports').status_code == 403
    assert client.get('/api/v1/performance/workflow/reports/export').status_code == 403
    assert client.get('/api/v1/performance/export/monthly').status_code == 403
    assert client.get('/api/v1/performance/workflow/monthly?mode=entry').status_code == 200
