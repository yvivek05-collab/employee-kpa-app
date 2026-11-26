from test_performance import post
from test_foundation import employee

BASE = '/api/v1/performance/workflow/security'


def test_custom_role_delete_requires_reassignment_first(admin):
    role = post(admin, BASE + '/roles', {'name': 'Test role'})
    assert role['name'] == 'Test role'
    assert admin.post(BASE + '/roles', json={'name': 'Test role'}).status_code == 409
    assert admin.post(BASE + '/roles', json={'name': '  test ROLE  '}).status_code == 409
    assert len([r for r in admin.get(BASE).json()['data']['roles'] if r['name'].lower() == 'test role']) == 1
    emp = post(admin, '/api/v1/employees', employee('DELETE_ROLE'))
    assert admin.post('/api/v1/accounts', json={'employee_id': emp['id'], 'role_id': role['id'], 'scope': 'organization'}).status_code == 422
    account = post(admin, '/api/v1/accounts', {'employee_id': emp['id'], 'role_id': role['id'], 'scope': 'self'})
    assert role['name'] in admin.get('/api/v1/performance/library/options').json()['data']['roles']
    listed = next(r for r in admin.get(BASE).json()['data']['roles'] if r['id'] == role['id'])
    assert listed['assigned_users'] == 1

    # An assigned role cannot be deleted until its employees are reassigned.
    refused = admin.delete(BASE + '/roles/' + role['id'])
    assert refused.status_code == 409 and 'Reassign' in refused.json()['message']
    other = post(admin, BASE + '/roles', {'name': 'Replacement role'})
    moved = admin.post(BASE + '/roles/' + role['id'] + '/reassign', json={'target_role_id': other['id']})
    assert moved.status_code == 200, moved.text
    assert moved.json()['data']['accounts_moved'] == 1
    state = admin.get(BASE).json()['data']
    assigned = next(a for a in state['accounts'] if a['employee_id'] == emp['id'])
    assert assigned['id'] == account['id']
    assert [g['role_id'] for g in assigned['grants']] == [other['id']]

    removed = admin.delete(BASE + '/roles/' + role['id'])
    assert removed.status_code == 200, removed.text
    assert role['name'] not in admin.get('/api/v1/performance/library/options').json()['data']['roles']
    built_in = next(r for r in state['roles'] if not r['custom'])
    assert admin.delete(BASE + '/roles/' + built_in['id']).status_code == 404


def test_custom_role_rename_keeps_grants_and_permissions(admin):
    role = post(admin, BASE + '/roles', {'name': 'Site Engineer'})
    post(admin, BASE + '/roles', {'name': 'Planner'})
    emp = post(admin, '/api/v1/employees', employee('RENAME_ROLE'))
    post(admin, '/api/v1/accounts', {'employee_id': emp['id'], 'role_id': role['id'], 'scope': 'self'})
    before = next(r for r in admin.get(BASE).json()['data']['roles'] if r['id'] == role['id'])
    assert admin.put(BASE + '/roles/' + role['id'], json={'name': ' planner '}).status_code == 409
    renamed = admin.put(BASE + '/roles/' + role['id'], json={'name': 'Senior Site Engineer'})
    assert renamed.status_code == 200, renamed.text
    after = next(r for r in admin.get(BASE).json()['data']['roles'] if r['id'] == role['id'])
    assert after['name'] == 'Senior Site Engineer'
    assert after['permissions'] == before['permissions'] and after['assigned_users'] == 1
    options = admin.get('/api/v1/performance/library/options').json()['data']['roles']
    assert 'Senior Site Engineer' in options and 'Site Engineer' not in options
    project_roles = admin.get('/api/v1/performance/project-masters/roles').json()['data']['items']
    assert 'Senior Site Engineer' in [r['name'] for r in project_roles]
    built_in = next(r for r in admin.get(BASE).json()['data']['roles'] if not r['custom'])
    assert admin.put(BASE + '/roles/' + built_in['id'], json={'name': 'Changed'}).status_code == 404
