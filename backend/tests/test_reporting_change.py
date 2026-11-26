"""Reporting officers edited from Employee Master go through the structure approval flow;
every employee signs in with the SAIL Personal Number."""
from uuid import uuid4
from test_performance import post, BASE
from test_foundation import employee

STRUCT = BASE + '/structures'


def published_chart(admin):
    people = [post(admin, '/api/v1/employees', employee('RC00' + str(i), full_name='Chart Person ' + str(i))) for i in range(4)]
    head, a, b, c = people
    version = post(admin, STRUCT, {'effective_from': '2026-01-01', 'reason': 'Initial chart'})
    url = STRUCT + '/' + version['id']
    rows = [{'employee_id': head['id'], 'manager_id': None, 'position': 'Head'},
            {'employee_id': a['id'], 'manager_id': head['id'], 'position': 'Manager A'},
            {'employee_id': b['id'], 'manager_id': head['id'], 'position': 'Manager B',
             'responsibilities': [{'id': str(uuid4()), 'text': 'Keep this responsibility', 'kpa_ids': []}]}]
    revision = lambda: admin.get(url + '/hierarchy').json()['data']['version']
    assert admin.put(url + '/hierarchy', json={'version': revision(), 'reason': 'Build chart', 'people': rows}).status_code == 200
    for action in ['submit', 'approve', 'publish']:
        post(admin, url + '/actions/' + action, {'version': revision(), 'reason': 'Approve chart'})
    return url, head, a, b, c


def act(admin, structure_id, action):
    url = STRUCT + '/' + structure_id
    version = admin.get(url + '/hierarchy').json()['data']['version']
    return admin.post(url + '/actions/' + action, json={'version': version, 'reason': 'Decision on reporting change'})


def test_every_employee_logs_in_with_personal_number(client, admin):
    created = post(admin, '/api/v1/employees', employee('SAIL777'))
    login = client.post('/api/v1/auth/login', json={'identifier': 'SAIL777', 'password': 'SAIL777'})
    assert login.status_code == 200, login.text
    token = 'Bearer ' + login.json()['data']['access_token']
    me = client.get('/api/v1/auth/me', headers={'Authorization': token}).json()['data']
    assert me['must_change_password'] is True and me['employee_id'] == created['id'] and me['grants'] == []
    # Until the default password is changed, nothing else can be opened.
    assert client.get('/api/v1/performance/workflow/my-plans', headers={'Authorization': token}).status_code == 403
    # Changing the Personal Number keeps the (still default) password equal to it.
    edit = admin.put('/api/v1/employees/' + created['id'], json={'employee_number': 'SAIL778', 'full_name': created['full_name'], 'version': created['version']})
    assert edit.status_code == 200, edit.text
    assert client.post('/api/v1/auth/login', json={'identifier': 'SAIL778', 'password': 'SAIL778'}).status_code == 200


def test_reporting_change_needs_approval_and_rejection_keeps_published(admin):
    url, head, a, b, c = published_chart(admin)
    current = admin.get(STRUCT + '/reporting/' + b['id']).json()['data']
    assert current['published']['manager']['id'] == head['id'] and current['pending'] is None
    assert current['published']['responsibilities'][0]['text'] == 'Keep this responsibility'

    change = admin.put(STRUCT + '/reporting/' + b['id'], json={'manager_id': a['id'], 'secondary_manager_id': head['id'], 'reason': 'Transfer to section A'})
    assert change.status_code == 200, change.text
    data = change.json()['data']
    assert data['published']['manager']['id'] == head['id']  # still in effect
    pending = data['pending']
    assert pending['status'] == 'Draft' and pending['manager']['id'] == a['id'] and pending['secondary_manager']['id'] == head['id']
    assert pending['responsibilities'][0]['text'] == 'Keep this responsibility'  # preserved in the copy

    # A new employee can be placed in the chart from Employee Master too.
    added = admin.put(STRUCT + '/reporting/' + c['id'], json={'manager_id': a['id'], 'reason': 'Join section A'})
    assert added.status_code == 200 and added.json()['data']['pending']['in_chart']
    # Same draft is reused, not a new version per change.
    assert added.json()['data']['pending']['structure_id'] == pending['structure_id']

    listing = admin.get(STRUCT + '/' + pending['structure_id'] + '/changes').json()['data']
    by_number = {row['employee']['employee_number']: row for row in listing['changes']}
    assert set(by_number['RC002']['changes']) == {'Reporting officer 1', 'Reporting officer 2'}
    assert by_number['RC003']['changes'] == ['Added to chart']

    assert act(admin, pending['structure_id'], 'submit').status_code == 200
    blocked = admin.put(STRUCT + '/reporting/' + a['id'], json={'manager_id': head['id'], 'secondary_manager_id': b['id'], 'reason': 'Another change'})
    assert blocked.status_code == 409  # one version in approval at a time
    assert act(admin, pending['structure_id'], 'reject').status_code == 200
    after_reject = admin.get(STRUCT + '/reporting/' + b['id']).json()['data']
    assert after_reject['published']['manager']['id'] == head['id']
    assert after_reject['pending']['status'] == 'Draft'

    for action in ['submit', 'approve', 'publish']:
        assert act(admin, pending['structure_id'], action).status_code == 200
    final = admin.get(STRUCT + '/reporting/' + b['id']).json()['data']
    assert final['published']['manager']['id'] == a['id'] and final['published']['secondary_manager']['id'] == head['id']
    assert final['pending'] is None
    chart = admin.get(STRUCT + '/' + pending['structure_id'] + '/hierarchy').json()['data']['people']
    member = next(p for p in chart if p['employee_id'] == b['id'])
    assert member['secondary_manager_name'] == head['full_name']
    # Employee List shows the published reporting officer.
    assert admin.get('/api/v1/employees/' + b['id']).json()['data']['reporting_officer_id'] == a['id']


def test_reporting_change_validation_and_permissions(client, admin):
    url, head, a, b, c = published_chart(admin)
    put = lambda who, body: admin.put(STRUCT + '/reporting/' + who['id'], json=dict(reason='Validation check', **body))
    assert put(b, {'manager_id': None}).status_code == 422                          # officer 1 required
    assert put(b, {'manager_id': a['id'], 'secondary_manager_id': a['id']}).status_code == 422
    assert put(b, {'manager_id': b['id']}).status_code == 422                       # self
    assert put(b, {'manager_id': c['id']}).status_code == 422                       # officer not in chart
    assert put(head, {'manager_id': a['id']}).status_code == 422                    # head has none
    assert put(a, {'manager_id': b['id'], 'secondary_manager_id': None}).status_code == 200
    assert put(b, {'manager_id': a['id']}).status_code == 422                       # cycle a<->b

    login = client.post('/api/v1/auth/login', json={'identifier': 'RC002', 'password': 'RC002'})
    token = {'Authorization': 'Bearer ' + login.json()['data']['access_token']}
    client.post('/api/v1/auth/change-password', headers=token, json={'current_password': 'RC002', 'password': 'NewPassword!2026'})
    login = client.post('/api/v1/auth/login', json={'identifier': 'RC002', 'password': 'NewPassword!2026'})
    token = {'Authorization': 'Bearer ' + login.json()['data']['access_token']}
    assert client.put(STRUCT + '/reporting/' + b['id'], headers=token, json={'manager_id': head['id'], 'reason': 'Employee attempt'}).status_code == 403
    assert client.get(STRUCT + '/reporting/' + b['id'], headers=token).status_code == 403
    # With no role at all the employee still sees their own card and responsibilities.
    own = client.get(url + '/hierarchy', headers=token).json()['data']['people']
    assert [p['employee_id'] for p in own] == [b['id']]
    assert own[0]['responsibilities'][0]['text'] == 'Keep this responsibility'
