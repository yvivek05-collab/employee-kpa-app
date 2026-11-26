"""2026-11-17: chart drag-and-drop reporting changes with a change log, reporting rights that
come from the organisation chart (no Reporting Officer role), structure approval by Department
Heads / alternates, annual targets and the people views."""
from test_performance import post, BASE
from test_reporting_change import published_chart, STRUCT


def login(client, number):
    first = client.post('/api/v1/auth/login', json={'identifier': number, 'password': number})
    token = {'Authorization': 'Bearer ' + first.json()['data']['access_token']}
    client.post('/api/v1/auth/change-password', headers=token, json={'current_password': number, 'password': 'NewPassword!2026'})
    again = client.post('/api/v1/auth/login', json={'identifier': number, 'password': 'NewPassword!2026'})
    return {'Authorization': 'Bearer ' + again.json()['data']['access_token']}


def test_chart_drag_needs_area_and_date_logs_change_and_blocks_cycles(admin):
    url, head, a, b, c = published_chart(admin)
    move = lambda who, to, **extra: admin.put(STRUCT + '/reporting/' + who['id'], json={'manager_id': to['id'], 'source': 'chart_drag', **extra})
    assert move(b, a).status_code == 422                                              # area + date required
    done = move(b, a, area_of_responsibility='Coordinate section A works', effective_date='2026-12-01')
    assert done.status_code == 200, done.text
    pending = done.json()['data']['pending']
    assert pending['manager']['id'] == a['id']
    assert 'Coordinate section A works' in [r['text'] for r in pending['responsibilities']]
    assert done.json()['data']['published']['manager']['id'] == head['id']           # not applied until published
    # a now has b below it: placing a under b would be circular.
    assert move(a, b, area_of_responsibility='x', effective_date='2026-12-01').status_code == 422
    log = admin.get(BASE + '/people/reporting-changes').json()['data']
    entry = next(r for r in log if r['employee']['id'] == b['id'])
    assert entry['old_manager']['id'] == head['id'] and entry['new_manager']['id'] == a['id']
    assert entry['effective_date'] == '2026-12-01' and entry['source'] == 'chart_drag' and entry['changed_by']


def test_reporting_rights_come_from_chart_and_department_head_approves(client, admin):
    url, head, a, b, c = published_chart(admin)
    # The removed roles cannot be assigned any more.
    security = admin.get(BASE + '/workflow/security').json()['data']
    assert not {'Reporting Officer', 'Structure Approver'} & {r['name'] for r in security['roles']}
    head_token = login(client, 'RC000')
    me = client.get('/api/v1/auth/me', headers=head_token).json()['data']
    assert any(g['scope'] == 'reports' and 'performance.approve' in g['permissions'] for g in me['grants'])
    mine = client.get(BASE + '/people/my-hierarchy', headers=head_token).json()['data']
    assert {r['id'] for r in mine['direct_reports']} == {a['id'], b['id']}
    # An ordinary employee sees their path and reporting officer.
    b_token = login(client, 'RC002')
    path = client.get(BASE + '/people/my-hierarchy', headers=b_token).json()['data']
    assert path['reporting_officer']['id'] == head['id'] and path['employee']['in_chart']
    profile = client.get(BASE + '/people/profile/' + a['id'], headers=b_token)
    assert profile.status_code == 404                                                # not in b's scope
    assert client.get(BASE + '/people/profile/' + b['id'], headers=b_token).status_code == 200


def test_alternate_structure_approver_is_logged(admin):
    url, head, a, b, c = published_chart(admin)
    added = admin.post(BASE + '/people/structure-approvers', json={'employee_id': c['id'], 'reason': 'ED Projects on leave'})
    assert added.status_code == 201, added.text
    assert admin.post(BASE + '/people/structure-approvers', json={'employee_id': c['id'], 'reason': 'Again'}).status_code == 409
    listing = admin.get(BASE + '/people/structure-approvers').json()['data']
    assert [x['employee']['id'] for x in listing['alternates']] == [c['id']]
    removed = admin.post(BASE + '/people/structure-approvers/' + listing['alternates'][0]['id'] + '/remove', json={'reason': 'Back from leave'})
    assert removed.status_code == 200
    kinds = [r['kind'] for r in admin.get(BASE + '/people/authority-changes').json()['data']]
    assert 'structure_approver_assigned' in kinds and 'structure_approver_removed' in kinds


def test_project_assignment_overview_lists_employees(admin):
    url, head, a, b, c = published_chart(admin)
    rows = admin.get(BASE + '/project-assignments/overview', params={'search': 'Chart Person'}).json()['data']
    assert {r['id'] for r in rows} >= {head['id'], a['id'], b['id'], c['id']}
    assert all(r['projects'] == [] for r in rows)
    assert admin.get(BASE + '/project-assignments/history', params={'employee_id': a['id']}).json()['data'] == []
