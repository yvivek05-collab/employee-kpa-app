"""Project-Manager KPAs, project KPA targets, the consolidated Target Management view and upload
reconciliation (2026-11-21)."""
import io
from datetime import date, timedelta

from openpyxl import Workbook
from sqlalchemy import select, func
from starlette.requests import Request

from app.models import (
    AnnualTarget, AppraisalCycle, EmployeeKpaPlan, KpaDefinition, Project, ProjectAssignment, ProjectRole, ProjectStatus, User,
)
from app.models.project_kpa import ProjectKpaLink, UploadBatch
from test_foundation import employee
from test_performance import post


def _request():
    r = Request({'type': 'http', 'headers': [], 'client': ('127.0.0.1', 1234)})
    r.state.request_id = 'project-kpa-test'
    return r


def _setup(admin, db):
    role = next(r for r in admin.get('/api/v1/roles').json()['data'] if r['name'] == 'Employee')
    people = []
    for number in ('PMK001', 'PMK002', 'PMK003'):
        e = post(admin, '/api/v1/employees', employee(number))
        post(admin, '/api/v1/accounts', {'employee_id': e['id'], 'password': 'TestPassword!123', 'role_id': role['id'], 'scope': 'self'})
        people.append(db.scalar(select(User).where(User.employee_id == e['id'])))
    org = people[0].organization_id
    day = date.today()
    cycle = AppraisalCycle(organization_id=org, name='FY Test', start_date=day.replace(day=1) - timedelta(days=40), end_date=day + timedelta(days=200))
    db.add(cycle)
    status = db.scalar(select(ProjectStatus).where(ProjectStatus.organization_id == org))
    stove = Project(organization_id=org, code='STOVE4', name='4th Stove for BF-5', status_id=status.id, lifecycle_status='Ongoing',
                    manager_id=people[0].employee_id, project_value=350000000)
    cob = Project(organization_id=org, code='COB2', name='Rebuilding of COB#2', status_id=status.id, lifecycle_status='Ongoing',
                  manager_id=people[0].employee_id, project_value=350000000)
    orphan = Project(organization_id=org, code='NOPM', name='Project without manager', status_id=status.id, lifecycle_status='Ongoing', project_value=350000000)
    db.add_all([stove, cob, orphan])
    db.flush()
    saved = admin.post('/api/v1/performance/library', json={'DARPAN_DEPT_CODE': 'PROJ', 'DARPAN_DEPT_NAME': 'Projects', 'KPA_CODE': 'NMR01',
                                                           'KPA_NAME': 'Near Miss Resolved', 'KPA_UNIT': 'NOS', 'Role': 'Employee'})
    assert saved.status_code == 200, saved.text
    kpa = db.scalar(select(KpaDefinition).where(KpaDefinition.code == 'NMR01'))
    return people, cycle, (stove, cob, orphan), kpa


def test_plant_level_project_does_not_raise_missing_manager_alert(admin, db):
    _, _, (_, _, orphan), kpa = _setup(admin, db)
    orphan.project_value = 10000000  # ₹1 crore: Plant Level AMR
    db.commit()
    _make_pm_kpa(admin, kpa)
    alerts = admin.get('/api/v1/performance/project-kpas/alerts').json()['data']
    assert not any(p['id'] == orphan.id for p in alerts['missing_pm'])



def test_old_kpa_notices_follow_current_scope_without_deleting_history(admin, db):
    from app.services.tenancy import notify
    people, _, (_, _, orphan), kpa = _setup(admin, db)
    orphan.project_value = 10000000
    db.commit()
    _make_pm_kpa(admin, kpa)
    notify(db, people[0].organization_id, "company_admin", "project_kpa_exceptions",
           "Project KPA assignments need attention", "Old warning: Project without manager")
    db.commit()
    notices = admin.get('/api/v1/notifications').json()['data']
    assert not any(n['kind'] == 'project_kpa_exceptions' for n in notices)
    from app.models.project_kpa import KpaPmProject
    db.refresh(kpa)
    kpa.pm_scope = 'selected'
    db.add(KpaPmProject(organization_id=people[0].organization_id, kpa_id=kpa.id, project_id=orphan.id, is_active=True))
    db.commit()
    notices = admin.get('/api/v1/notifications').json()['data']
    relevant = [n for n in notices if n['kind'] == 'project_kpa_exceptions']
    assert len(relevant) == 1
    assert 'Project without manager' in relevant[0]['message']

def _make_pm_kpa(admin, kpa):
    r = admin.post('/api/v1/performance/library/edit', json={'id': kpa.id, 'version': kpa.version, 'KPA_NAME': kpa.name, 'Role': 'Employee',
                                                             'project_wise': True, 'assign_to_pm': True, 'pm_scope': 'ongoing'})
    assert r.status_code == 200, r.text


def test_project_manager_gets_one_line_per_project_and_reassignment_is_controlled(admin, db):
    from app.services.kpa_library import personal_plans
    from app.services import project_kpa
    (pm, other, newpm), cycle, (stove, cob, orphan), kpa = _setup(admin, db)
    _make_pm_kpa(admin, kpa)
    rows = personal_plans(db, _request(), pm, cycle)
    assert sorted(r['kpa_name'] for r in rows) == ['Near Miss Resolved (4th Stove for BF-5)', 'Near Miss Resolved (Rebuilding of COB#2)']
    # The role holder who is not the Project Manager does not get it.
    assert personal_plans(db, _request(), other, cycle) == []
    # Idempotent: no duplicate assignment.
    project_kpa.sync(db, _request(), pm)
    assert db.scalar(select(func.count()).select_from(ProjectKpaLink).where(ProjectKpaLink.status == 'Active')) == 2
    # Exception: project without a Project Manager.
    alerts = admin.get('/api/v1/performance/project-kpas/alerts').json()['data']
    assert [p['name'] for p in alerts['missing_pm']] == ['Project without manager']
    # The Project Manager changes in Project Monitoring: the KPA moves to the new manager automatically (from today).
    stove.manager_id = newpm.employee_id
    db.flush()
    effective = date.today()
    result = project_kpa.safe_sync(db, _request(), pm, {stove.id})
    assert result['moved'] == 1
    assert [r['kpa_name'] for r in personal_plans(db, _request(), newpm, cycle)] == ['Near Miss Resolved (4th Stove for BF-5)']
    alerts = admin.get('/api/v1/performance/project-kpas/alerts').json()['data']
    assert alerts['reassign'] == []
    # A manager removed without a successor still waits for the administrator.
    cob.manager_id = None
    db.flush()
    project_kpa.safe_sync(db, _request(), pm, {cob.id})
    alerts = admin.get('/api/v1/performance/project-kpas/alerts').json()['data']
    assert [x['project']['name'] for x in alerts['reassign']] == ['Rebuilding of COB#2']
    cob.manager_id = pm.employee_id  # restored: nothing to do
    db.flush()
    # The old manager keeps the history (line ended the day before) and still has the other project.
    old_line = db.scalar(select(EmployeeKpaPlan).where(EmployeeKpaPlan.employee_id == pm.employee_id, EmployeeKpaPlan.kpa_name.like('%Stove%')))
    assert old_line.effective_to == effective - timedelta(days=1)
    assert [r['kpa_name'] for r in personal_plans(db, _request(), pm, cycle)] == ['Near Miss Resolved (Rebuilding of COB#2)']
    history = admin.get('/api/v1/performance/project-kpas/history').json()['data']
    assert sorted(h['status'] for h in history) == ['Active', 'Active', 'Ended']


def test_existing_role_line_is_reused_not_duplicated(admin, db):
    from app.services.kpa_library import personal_plans
    (pm, other, newpm), cycle, (stove, cob, orphan), kpa = _setup(admin, db)
    org = pm.organization_id
    kpa.project_wise = True
    db.flush()
    prole = ProjectRole(organization_id=org, code='SEC_reuse', name='Reuse role')
    db.add(prole)
    db.flush()
    db.add(ProjectAssignment(organization_id=org, employee_id=pm.employee_id, project_id=stove.id, role_id=prole.id, effective_from=cycle.start_date))
    db.flush()
    before = personal_plans(db, _request(), pm, cycle)
    assert [r['kpa_name'] for r in before] == ['Near Miss Resolved (4th Stove for BF-5)']
    _make_pm_kpa(admin, db.get(KpaDefinition, kpa.id))
    after = personal_plans(db, _request(), pm, cycle)
    assert sorted(r['kpa_name'] for r in after) == ['Near Miss Resolved (4th Stove for BF-5)', 'Near Miss Resolved (Rebuilding of COB#2)']
    assert before[0]['id'] in {r['id'] for r in after}  # same line, now linked to the Project Manager
    stove_lines = db.scalar(select(func.count()).select_from(EmployeeKpaPlan).where(
        EmployeeKpaPlan.employee_id == pm.employee_id, EmployeeKpaPlan.kpa_name == 'Near Miss Resolved (4th Stove for BF-5)'))
    assert stove_lines == 1


def test_project_target_is_approved_applied_locked_and_shown_in_consolidated_view(admin, db):
    from app.services.kpa_library import personal_plans
    from app.services import role_targets
    (pm, other, newpm), cycle, (stove, cob, orphan), kpa = _setup(admin, db)
    _make_pm_kpa(admin, kpa)
    personal_plans(db, _request(), pm, cycle)
    base = '/api/v1/performance/project-kpas'
    body = {'cycle_id': cycle.id, 'project_id': stove.id, 'kpa_id': kpa.id, 'target_type': 'Number', 'target_value': '12',
            'frequency': 'Monthly', 'weightage': '10'}
    created = admin.post(base + '/targets', json=body)
    assert created.status_code == 201, created.text
    assert admin.post(base + '/targets', json=body).status_code == 409  # one target per year + project + KPA
    approved = admin.post(base + f"/targets/{created.json()['data']['id']}/approve", json={})
    assert approved.status_code == 200, approved.text
    assert approved.json()['data']['applied'] == 1
    link = db.scalar(select(ProjectKpaLink).where(ProjectKpaLink.project_id == stove.id))
    plan = db.get(EmployeeKpaPlan, link.plan_id)
    assert plan.weightage == '10'
    t = db.scalar(select(AnnualTarget).where(AnnualTarget.plan_id == plan.id))
    assert t.target == '12' and t.status == 'Approved'
    import pytest
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        role_targets.refuse_if_managed(db, plan.id, cycle.id)
    rows = admin.get(base, params={'cycle_id': cycle.id}).json()['data']['rows']
    stove_row = next(r for r in rows if r['project_id'] == stove.id)
    assert stove_row['assignment_status'] == 'Assigned' and stove_row['target']['status'] == 'Approved'
    view = admin.get(base + '/consolidated', params={'cycle_id': cycle.id})
    assert view.status_code == 200, view.text
    kinds = {(r['type'], r['project_name'], r['status']) for r in view.json()['data']['rows']}
    assert ('Project', '4th Stove for BF-5', 'Approved') in kinds
    assert ('Project', 'Project without manager', 'No Project Manager') in kinds
    history = admin.get(base + f"/targets/{created.json()['data']['id']}/history").json()['data']
    assert [h['action'] for h in history] == ['created', 'approved']


def _xlsx(rows):
    book = Workbook()
    ws = book.active
    for r in rows:
        ws.append(r)
    stream = io.BytesIO()
    book.save(stream)
    return stream.getvalue()


def test_kpa_library_upload_is_reconciled_before_saving(admin, db):
    base = '/api/v1/performance/library'
    assert admin.post(base, json={'DARPAN_DEPT_CODE': 'PROJ', 'DARPAN_DEPT_NAME': 'Projects', 'KPA_CODE': 'REC01',
                                  'KPA_NAME': 'Capex achieved', 'KPA_UNIT': 'NOS', 'Role': 'Employee'}).status_code == 200
    head = ['DARPAN_DEPT_CODE', 'DARPAN_DEPT_NAME', 'KPA_CODE', 'KPA_NAME', 'KPA_UNIT', 'Role', 'Others']
    body = _xlsx([head,
                  ['PROJ', 'Projects', 'REC01', 'Capex achieved %', 'NOS', 'Employee', 'note'],      # modified name
                  ['PROJ', 'Project Dept', 'REC02', 'Safety walks', 'NOS', 'Employee', ''],          # new, dept conflict
                  ['PROJ', 'Projects', 'REC02', 'Safety walks again', 'NOS', 'Employee', ''],        # duplicate
                  ['PROJ', 'Projects', 'REC 03', 'Toolbox talks', 'NOS', 'No such role', '']])       # error (bad code), unknown role = warning
    r = admin.post('/api/v1/performance/uploads/kpa_library/preview', params={'filename': 'kpas.xlsx'}, content=body)
    assert r.status_code == 200, r.text
    batch = r.json()['data']
    by_row = {x['row']: x for x in batch['rows']}
    assert (by_row[2]['kind'], by_row[2]['status']) == ('Modified', 'OK')
    name = next(c for c in by_row[2]['cells'] if c['column'] == 'KPA_NAME')
    assert name['existing'] == 'Capex achieved' and name['uploaded'] == 'Capex achieved %' and name['changed']
    others = next(c for c in by_row[2]['cells'] if c['column'] == 'Others')
    assert others['level'] == 'info'
    assert (by_row[3]['kind'], by_row[3]['status']) == ('New', 'Conflict')
    assert 4 not in by_row  # same KPA code repeated: merged into row 3 (roles combined)
    assert any('row(s) 4' in m['text'] for m in by_row[3]['messages'])
    assert by_row[5]['status'] == 'Error'
    # Nothing was saved by the preview.
    assert db.scalar(select(func.count()).select_from(KpaDefinition)) == 1
    url = f"/api/v1/performance/uploads/{batch['id']}/apply"
    # An error row cannot be accepted as it is.
    refused = admin.post(url, json={'decisions': [{'row': 5, 'action': 'accept'}]})
    assert refused.status_code == 422, refused.text
    # Modified row skipped (no explicit accept), conflict confirmed, duplicate rejected, error corrected.
    applied = admin.post(url, json={'decisions': [{'row': 2, 'action': 'skip'}, {'row': 3, 'action': 'accept'},
                                                  {'row': 5, 'action': 'correct', 'values': {'KPA_CODE': 'REC03'}}]})
    assert applied.status_code == 200, applied.text
    result = applied.json()['data']['result']
    assert result['saved'] == 2 and result['corrected'] == 1 and result['rejected'] == 0
    codes = dict(db.execute(select(KpaDefinition.code, KpaDefinition.name)).all())
    assert codes == {'REC01': 'Capex achieved', 'REC02': 'Safety walks', 'REC03': 'Toolbox talks'}
    assert admin.post(url, json={'decisions': [{'row': 2, 'action': 'accept'}]}).status_code == 409  # applied once
    stored = db.get(UploadBatch, batch['id'])
    assert stored.status == 'Applied' and stored.created_by_name is not None
    listed = admin.get('/api/v1/performance/uploads', params={'module': 'kpa_library'}).json()['data']
    assert listed[0]['id'] == batch['id'] and listed[0]['status'] == 'Applied'
    assert admin.get(f"/api/v1/performance/uploads/{batch['id']}/report.xlsx").status_code == 200


def test_upload_choose_old_or_new_value_per_column(admin, db):
    assert admin.post('/api/v1/performance/library', json={'DARPAN_DEPT_CODE': 'PRJ', 'DARPAN_DEPT_NAME': 'Projects', 'KPA_CODE': 'CH01',
                                                           'KPA_NAME': 'Old name', 'KPA_UNIT': 'NOS', 'Role': 'Employee'}).status_code == 200
    body = _xlsx([['DARPAN_DEPT_CODE', 'DARPAN_DEPT_NAME', 'KPA_CODE', 'KPA_NAME', 'KPA_UNIT', 'Role'],
                  ['NEWD', 'Projects', 'CH01', 'New name', 'NOS', 'Employee']])
    batch = admin.post('/api/v1/performance/uploads/kpa_library/preview', params={'filename': 'k.xlsx'}, content=body).json()['data']
    row = batch['rows'][0]
    assert {c['column'] for c in row['cells'] if c['changed']} == {'KPA_NAME', 'DARPAN_DEPT_CODE'}
    # Keep the name already in the system, take the uploaded department code.
    r = admin.post(f"/api/v1/performance/uploads/{batch['id']}/apply",
                   json={'decisions': [{'row': row['row'], 'action': 'accept', 'choices': {'KPA_NAME': 'old', 'DARPAN_DEPT_CODE': 'new'}}]})
    assert r.status_code == 200, r.text
    db.expire_all()
    k = db.scalar(select(KpaDefinition).where(KpaDefinition.code == 'CH01'))
    assert (k.name, k.darpan_dept_code) == ('Old name', 'NEWD')
    assert r.json()['data']['decisions'][0]['choices'] == {'KPA_NAME': 'old', 'DARPAN_DEPT_CODE': 'new'}


def test_target_sheet_upload_reconciliation(admin, db):
    from app.api.v1.kpa_targets import HEAD
    assert admin.post('/api/v1/performance/library', json={'DARPAN_DEPT_CODE': '', 'DARPAN_DEPT_NAME': '', 'KPA_CODE': 'TS01',
                                                           'KPA_NAME': 'Coal handled', 'KPA_UNIT': 'NOS', 'Role': ''}).status_code == 200
    org = db.scalar(select(KpaDefinition.organization_id))
    cycle = AppraisalCycle(organization_id=org, name='FY 2026-27', start_date=date(2026, 4, 1), end_date=date(2027, 3, 31))
    db.add(cycle)
    db.flush()
    rows = [['KPA Target Template', 'Financial Year', cycle.name, 'Cycle ID', cycle.id], ['note'], HEAD + ['Others'],
            ['TS01', 'Coal handled', 'NOS', *[10] * 12, 100, 'ok', 'extra info'],
            ['XX99', 'Unknown', 'NOS', *[None] * 12, None, '', '']]
    r = admin.post('/api/v1/performance/uploads/target_sheet/preview', params={'filename': 't.xlsx', 'cycle_id': cycle.id}, content=_xlsx(rows))
    assert r.status_code == 200, r.text
    batch = r.json()['data']
    first, second = batch['rows']
    assert first['kind'] == 'New' and first['status'] == 'Conflict'  # monthly total 120 differs from annual 100
    assert second['status'] == 'Error'
    applied = admin.post(f"/api/v1/performance/uploads/{batch['id']}/apply", json={'decisions': [{'row': first['row'], 'action': 'correct', 'values': {'Annual Target': '120'}}, {'row': second['row'], 'action': 'skip'}]})
    assert applied.status_code == 200, applied.text
    sheet = admin.get('/api/v1/performance/targets/sheet', params={'cycle_id': cycle.id}).json()['data']
    row = next(x for x in sheet['rows'] if x['code'] == 'TS01')
    assert row['annual'] == 120 and row['months'] == [10] * 12


def test_upload_several_roles_in_one_cell(admin, db):
    other = post(admin, '/api/v1/performance/workflow/security/roles', {'name': 'Second role'})['name']
    body = _xlsx([['DARPAN_DEPT_CODE', 'DARPAN_DEPT_NAME', 'KPA_CODE', 'KPA_NAME', 'KPA_UNIT', 'Role'],
                  ['P', 'Projects', 'MR01', 'Two roles', 'NOS', f'Employee, {other}']])
    batch = admin.post('/api/v1/performance/uploads/kpa_library/preview', params={'filename': 'k.xlsx'}, content=body).json()['data']
    assert batch['rows'][0]['status'] == 'OK' and batch['rows'][0]['kind'] == 'New'
    assert admin.post(f"/api/v1/performance/uploads/{batch['id']}/apply", json={'decisions': [{'row': 2, 'action': 'accept'}]}).status_code == 200
    row = next(r for r in admin.get('/api/v1/performance/library').json()['data'] if r['KPA_CODE'] == 'MR01')
    assert sorted(row['roles']) == sorted(['Employee', other])


def test_darpan_file_with_one_row_per_role_and_blank_units(admin, db):
    other = post(admin, '/api/v1/performance/workflow/security/roles', {'name': 'Role Two'})['name']
    body = _xlsx([['DARPAN_DEPT_CODE', 'DARPAN_DEPT_NAME', 'KPA_CODE', 'KPA_NAME', 'KPA_UNIT', 'Role'],
                  ['P', 'Projects', 100000552, '% KPAs with CPMS data validated', None, 'Employee'],
                  ['P', 'Projects', 100000552, '% KPAs with CPMS data validated', None, other],
                  ['P', 'Projects', 100000552, '% KPAs with CPMS data validated', None, 'Missing Role'],
                  ['P', 'Projects', 100000553, 'Second KPA', 'NOS', 'Employee']])
    batch = admin.post('/api/v1/performance/uploads/kpa_library/preview', params={'filename': 'darpan.xlsx'}, content=body).json()['data']
    assert [(r['row'], r['kind'], r['status']) for r in batch['rows']] == [(2, 'New', 'Warning'), (5, 'New', 'OK')]
    r = admin.post(f"/api/v1/performance/uploads/{batch['id']}/apply", json={'decisions': [{'row': 2, 'action': 'accept'}, {'row': 5, 'action': 'accept'}]})
    assert r.status_code == 200, r.text
    row = next(x for x in admin.get('/api/v1/performance/library').json()['data'] if x['KPA_CODE'] == '100000552')
    assert sorted(row['roles']) == sorted(['Employee', other])


def test_bulk_edit_kpas_admin_only(admin, db):
    other = post(admin, '/api/v1/performance/workflow/security/roles', {'name': 'Bulk Role'})['name']
    for code in ('BE01', 'BE02', 'BE03'):
        assert admin.post('/api/v1/performance/library', json={'DARPAN_DEPT_CODE': 'P', 'DARPAN_DEPT_NAME': 'Projects', 'KPA_CODE': code,
                                                               'KPA_NAME': 'Bulk ' + code, 'KPA_UNIT': 'NOS', 'Role': 'Employee'}).status_code == 200
    rows = {r['KPA_CODE']: r for r in admin.get('/api/v1/performance/library').json()['data']}
    ids = [rows[c]['id'] for c in ('BE01', 'BE02')]
    r = admin.post('/api/v1/performance/library/bulk-edit', json={'ids': ids, 'role_mode': 'add', 'Role': other, 'evidence_required': False,
                                                                 'DARPAN_DEPT_NAME': 'Projects Dept'})
    assert r.status_code == 200, r.text
    rows = {r['KPA_CODE']: r for r in admin.get('/api/v1/performance/library').json()['data']}
    assert sorted(rows['BE01']['roles']) == sorted(['Employee', other]) and rows['BE01']['evidence_required'] is False
    assert rows['BE02']['DARPAN_DEPT_NAME'] == 'Projects Dept' and rows['BE02']['KPA_NAME'] == 'Bulk BE02'
    assert rows['BE03']['roles'] == ['Employee'] and rows['BE03']['DARPAN_DEPT_NAME'] == 'Projects'  # not selected: unchanged
    r = admin.post('/api/v1/performance/library/bulk-edit', json={'ids': ids, 'role_mode': 'remove', 'Role': 'Employee'})
    assert r.status_code == 200, r.text
    rows = {r['KPA_CODE']: r for r in admin.get('/api/v1/performance/library').json()['data']}
    assert rows['BE01']['roles'] == [other]


def test_role_change_keeps_shared_kpas_and_resync_repairs(admin, db):
    from app.services.kpa_library import personal_plans
    from datetime import date, timedelta
    old = post(admin, '/api/v1/performance/workflow/security/roles', {'name': 'Old Role X'})
    new = post(admin, '/api/v1/performance/workflow/security/roles', {'name': 'New Role Y'})
    for code, role in (('SH01', 'Old Role X'), ('SH01', 'New Role Y'), ('ON01', 'Old Role X'), ('NW01', 'New Role Y')):
        assert admin.post('/api/v1/performance/library', json={'DARPAN_DEPT_CODE': '', 'DARPAN_DEPT_NAME': '', 'KPA_CODE': code,
                                                               'KPA_NAME': 'KPA ' + code, 'KPA_UNIT': 'NOS', 'Role': role}).status_code == 200
    e = post(admin, '/api/v1/employees', employee('ROLECHG1'))
    account = db.scalar(select(User).where(User.employee_id == e['id']))
    base = f'/api/v1/performance/workflow/security/accounts/{account.id}'
    assert admin.post(base + '/grant', json={'role_id': old['id'], 'scope': 'self'}).status_code == 200
    assert admin.delete(base + f"/roles/{old['id']}").status_code == 200
    assert admin.post(base + '/grant', json={'role_id': new['id'], 'scope': 'self'}).status_code == 200
    db.expire_all()
    user = db.get(User, account.id)
    cycle = AppraisalCycle(organization_id=user.organization_id, name='RC', start_date=date.today() - timedelta(days=30), end_date=date.today() + timedelta(days=200))
    db.add(cycle); db.flush()
    codes = sorted(r['kpa_code'] for r in personal_plans(db, _request(), user, cycle))
    assert codes == ['NW01', 'SH01']  # the KPA shared with the removed role is not lost
    r = admin.post('/api/v1/performance/library/resync')
    assert r.status_code == 200, r.text


def test_match_single_project_kpas_to_their_project_manager(admin, db):
    from app.services.kpa_library import personal_plans
    (pm, other, newpm), cycle, (stove, cob, orphan), kpa = _setup(admin, db)
    assert admin.post('/api/v1/performance/library', json={'DARPAN_DEPT_CODE': 'P', 'DARPAN_DEPT_NAME': 'Projects', 'KPA_CODE': 'DPMS-COB',
                                                           'KPA_NAME': '% of DPMS updates on monthly basis (Rebuilding of COB#2)', 'KPA_UNIT': 'NOS', 'Role': 'Employee'}).status_code == 200
    stove.manager_id = newpm.employee_id
    db.flush()
    proposals = admin.get('/api/v1/performance/project-kpas/match').json()['data']['items']
    item = next(i for i in proposals if i['code'] == 'DPMS-COB')
    assert item['project_id'] == cob.id and item['suffix'] == 'Rebuilding of COB#2'
    assert all(i['code'] != 'NMR01' for i in proposals)  # no project in brackets: not proposed
    r = admin.post('/api/v1/performance/project-kpas/match', json={'items': [{'kpa_id': item['kpa_id'], 'project_id': cob.id}]})
    assert r.status_code == 200, r.text
    db.expire_all()
    mine = [x['kpa_name'] for x in personal_plans(db, _request(), pm, cycle)]
    assert '% of DPMS updates on monthly basis (Rebuilding of COB#2)' in mine  # COB#2 manager, name not doubled
    assert all('COB#2' not in x['kpa_name'] for x in personal_plans(db, _request(), other, cycle))  # role holder: no
    assert all('COB#2' not in x['kpa_name'] for x in personal_plans(db, _request(), newpm, cycle))  # other project's PM: no


def test_project_without_manager_shifts_automatically_when_manager_is_set(admin, db):
    from app.services.kpa_library import personal_plans
    from app.services import project_kpa
    (pm, other, newpm), cycle, (stove, cob, orphan), kpa = _setup(admin, db)
    _make_pm_kpa(admin, kpa)
    rows = admin.get('/api/v1/performance/project-kpas', params={'cycle_id': cycle.id}).json()['data']['rows']
    assert next(r for r in rows if r['project_id'] == orphan.id)['assignment_status'] == 'No Project Manager'
    # The Project Manager is set later (Project Monitoring / Project Master call the same sync on save).
    orphan.manager_id = newpm.employee_id
    db.flush()
    project_kpa.safe_sync(db, _request(), pm, {orphan.id})
    assert [r['kpa_name'] for r in personal_plans(db, _request(), newpm, cycle)] == ['Near Miss Resolved (Project without manager)']
    rows = admin.get('/api/v1/performance/project-kpas', params={'cycle_id': cycle.id}).json()['data']['rows']
    assert next(r for r in rows if r['project_id'] == orphan.id)['assignment_status'] == 'Assigned'


def test_project_kpa_shows_only_to_its_own_project_manager(admin, db):
    """2026-11-28: a KPA naming its project ("… (4th Stove for BF-5)") goes only to that project's manager, for that
    project; role-route lines of other people are removed (or closed when they hold reported values)."""
    from app.models import BusinessRole, EmployeeBusinessRole, MonthlyPerformance, AppraisalPeriod
    from app.services import project_kpa
    (pm, other, third), cycle, (stove, cob, orphan), kpa = _setup(admin, db)
    org = pm.organization_id
    role = db.scalar(select(BusinessRole).where(BusinessRole.organization_id == org, BusinessRole.code.startswith('SEC_')))
    start = cycle.start_date
    db.flush()
    end = start + timedelta(days=27)
    period = AppraisalPeriod(cycle_id=cycle.id, start_date=start, end_date=end, submission_open_date=end, submission_deadline=end,
                             grace_deadline=end, verification_deadline=end, lock_date=end)
    db.add(period)
    stray = {}
    for person in (other, third, pm):  # lines from the role route, before the KPA became a Project-Manager KPA
        a = EmployeeBusinessRole(organization_id=org, employee_id=person.employee_id, role_id=role.id, effective_from=start)
        db.add(a); db.flush()
        p = EmployeeKpaPlan(organization_id=org, employee_id=person.employee_id, assignment_id=a.id, kpa_id=kpa.id, kpa_code=kpa.code,
                            kpa_name=kpa.name, unit_name='Number', value_type='Number', aggregation='Sum', evidence_required=False,
                            effective_from=start)
        db.add(p); db.flush()
        stray[person.id] = p.id
    db.add(MonthlyPerformance(organization_id=org, employee_id=third.employee_id, plan_id=stray[third.id], period_id=period.id,
                              target='5', actual='3'))
    db.flush()
    kpa.name = 'Near Miss Resolved (4th Stove for BF-5)'
    db.flush()
    _make_pm_kpa(admin, db.get(KpaDefinition, kpa.id))
    project_kpa.sync(db, _request(), pm)
    db.expire_all()
    live = lambda e: [p for p in db.scalars(select(EmployeeKpaPlan).where(EmployeeKpaPlan.employee_id == e.employee_id,  # noqa: E731
                                                                          EmployeeKpaPlan.kpa_id == kpa.id))
                      if p.effective_to is None or p.effective_to >= date.today()]
    links = list(db.scalars(select(ProjectKpaLink).where(ProjectKpaLink.kpa_id == kpa.id, ProjectKpaLink.status == 'Active')))
    assert [l.project_id for l in links] == [stove.id]  # not COB#2, although the same manager runs it
    assert [p.id for p in live(pm)] == [links[0].plan_id]  # only the project line; the role-route line is gone
    assert live(other) == [] and db.get(EmployeeKpaPlan, stray[other.id]) is None  # nothing reported: removed
    kept = db.get(EmployeeKpaPlan, stray[third.id])  # reported values: closed, kept as history
    assert kept is not None and kept.effective_to < date.today() and live(third) == []
