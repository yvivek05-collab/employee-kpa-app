from test_performance import post
from test_foundation import employee

SECURITY = '/api/v1/performance/workflow/security'
NEW_PASSWORD = 'Reset-By-Admin-2026!'


def login(client, identifier, password):
    return client.post('/api/v1/auth/login', json={'identifier': identifier, 'password': password})


def test_admin_resets_employee_password(admin):
    role = post(admin, SECURITY + '/roles', {'name': 'Reset test'})
    emp = post(admin, '/api/v1/employees', employee('R700001'))
    post(admin, '/api/v1/accounts', {'employee_id': emp['id'], 'role_id': role['id'], 'scope': 'self'})
    accounts = admin.get(SECURITY).json()['data']['accounts']
    account = next(a for a in accounts if a['employee_id'] == emp['id'])
    own = next(a for a in accounts if a['email'] == 'admin@example.org')
    url = SECURITY + '/accounts/' + account['id'] + '/reset-password'

    # A password the administrator chooses must still meet the password rule.
    assert admin.post(url, json={'password': 'short'}).status_code == 422
    assert login(admin, 'R700001', 'R700001').status_code == 200
    chosen = admin.post(url, json={'password': NEW_PASSWORD})
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()['data'] == {'must_change_password': True, 'mode': 'administrator-set'}
    assert login(admin, 'R700001', 'R700001').status_code in (400, 401)
    assert login(admin, 'R700001', NEW_PASSWORD).status_code == 200

    # Blank puts the account back on the SAIL Personal Number.
    default = admin.post(url, json={})
    assert default.status_code == 200, default.text
    assert default.json()['data']['mode'] == 'personal-number'
    assert login(admin, 'R700001', NEW_PASSWORD).status_code in (400, 401)
    assert login(admin, 'R700001', 'R700001').status_code == 200

    # Administrators change their own password through Change password, with the current one.
    assert admin.post(SECURITY + '/accounts/' + own['id'] + '/reset-password', json={'password': NEW_PASSWORD}).status_code == 422
