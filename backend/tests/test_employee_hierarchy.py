import io
from uuid import uuid4
from openpyxl import load_workbook
from test_performance import post, BASE
from test_foundation import employee


def setup(admin):
    employees = [post(admin, '/api/v1/employees', employee('H00' + str(i), full_name='Hierarchy Person ' + str(i))) for i in range(3)]
    version = post(admin, BASE + '/structures', {'effective_from': '2026-01-01', 'reason': 'Hierarchy test'})
    url = BASE + '/structures/' + version['id']
    people = [{'employee_id': e['id'], 'manager_id': employees[0]['id'] if i else None, 'position': 'Manager' if not i else 'Engineer', 'responsibilities': [{'id': str(uuid4()), 'text': 'Coordinate project milestones', 'kpa_ids': []}]} for i, e in enumerate(employees)]
    return url, people


def save(admin, url, people, revision=None):
    revision = revision or admin.get(url + '/hierarchy').json()['data']['version']
    return admin.put(url + '/hierarchy', json={'version': revision, 'reason': 'Save hierarchy changes', 'people': people})


def test_save_validation_clone_delete_and_exports(admin):
    url, people = setup(admin)
    original = admin.get('/api/v1/employees/' + people[0]['employee_id']).json()
    result = save(admin, url, people)
    assert result.status_code == 200, result.text
    data = result.json()['data']
    assert len(data['people']) == 3
    assert save(admin, url, people, data['version'] - 1).status_code == 409
    assert save(admin, url, people + [people[0]]).status_code == 422
    cyclic = [dict(p) for p in people]
    cyclic[0]['manager_id'] = cyclic[1]['employee_id']
    assert save(admin, url, cyclic).status_code == 422
    assert save(admin, url, people[1:]).status_code == 422
    invalid = [dict(p) for p in people]
    invalid[0]['project_ids'] = ['foreign-project']
    assert save(admin, url, invalid).status_code == 422
    assert len(admin.get(url + '/hierarchy').json()['data']['people']) == 3
    assert admin.get('/api/v1/employees/' + people[0]['employee_id']).json() == original
    for format, prefix in [('pdf', b'%PDF'), ('png', b'\x89PNG'), ('xlsx', b'PK'), ('docx', b'PK'), ('pptx', b'PK')]:
        response = admin.get(url + '/hierarchy/export/' + format)
        assert response.status_code == 200, response.text[:300]
        assert response.content.startswith(prefix)
        if format == 'docx':
            from docx import Document
            doc = Document(io.BytesIO(response.content))
            assert any('Coordinate project milestones' in p.text for p in doc.paragraphs)
        if format == 'pptx':
            from pptx import Presentation
            deck = Presentation(io.BytesIO(response.content))
            assert len(deck.slides) == 4
    clone = post(admin, BASE + '/structures', {'effective_from': '2026-02-01', 'reason': 'Clone hierarchy', 'source_id': url.rsplit('/', 1)[1]})
    cloned = admin.get(BASE + '/structures/' + clone['id'] + '/hierarchy').json()['data']
    assert len(cloned['people']) == 3
    assert {a['id'] for p in cloned['people'] for a in p['responsibilities']}.isdisjoint({a['id'] for p in people for a in p['responsibilities']})
    # Removal leaves no duplicate masters or orphan reporting rows.
    remaining = [dict(people[1], manager_id=None),dict(people[2], manager_id=people[1]['employee_id'])]
    assert save(admin, url, remaining).status_code == 200
    assert len(admin.get(url).json()['data']['reporting']) == 1
    revision = admin.get(url + '/hierarchy').json()['data']['version']
    deleted = admin.request('DELETE', url, json={'version': revision, 'reason': 'Remove obsolete version'})
    assert deleted.status_code == 200, deleted.text
    assert admin.get(url).status_code == 404
    assert admin.get(url + '/hierarchy').status_code == 404
    assert all(v['id'] != url.rsplit('/', 1)[1] for v in admin.get(BASE + '/structures').json()['data'])
    assert admin.get('/api/v1/employees/' + people[0]['employee_id']).status_code == 200


def test_excel_preview_does_not_save_and_rejects_duplicates(admin):
    url, people = setup(admin)
    assert save(admin, url, people).status_code == 200
    before = admin.get(url + '/hierarchy').json()['data']
    content = admin.get(url + '/hierarchy/export/xlsx').content
    preview = admin.post(url + '/hierarchy/import', content=content)
    assert preview.status_code == 200, preview.text
    assert preview.json()['data']['updated'] == 3
    assert admin.get(url + '/hierarchy').json()['data'] == before
    book = load_workbook(io.BytesIO(content))
    book['Employees'].append([c.value for c in book['Employees'][2]])
    stream = io.BytesIO(); book.save(stream)
    assert admin.post(url + '/hierarchy/import', content=stream.getvalue()).status_code == 422
    assert admin.post(url + '/hierarchy/import', content=b'not an xlsx').status_code == 422


def test_employee_can_only_read_own_published_hierarchy(admin):
    from test_performance import employee_login
    url, people = setup(admin)
    assert save(admin, url, people).status_code == 200
    level = post(admin, BASE + '/structures/levels', {'code': 'UNIT', 'name': 'Unit'})
    revision = lambda: admin.get(url + '/hierarchy').json()['data']['version']
    post(admin, url + '/nodes', {'code': 'ROOT', 'name': 'Root', 'type_id': level['id'], 'effective_from': '2026-01-01', 'reason': 'Add organisation root', 'version': revision()})
    for action in ['submit', 'approve', 'publish']:
        post(admin, url + '/actions/' + action, {'version': revision(), 'reason': 'Approve saved version'})
    assert save(admin, url, people).status_code == 409
    person = admin.get('/api/v1/employees/' + people[1]['employee_id']).json()['data']
    employee_login(admin, person)
    result = admin.get(url + '/hierarchy')
    assert result.status_code == 200, result.text
    assert [p['employee_id'] for p in result.json()['data']['people']] == [person['id']]
    assert result.json()['data']['can_edit'] is False
    assert admin.get(url).status_code == 200
    assert admin.request('DELETE', url, json={'version': 1, 'reason': 'Employee deletion attempt'}).status_code == 403
    assert admin.put(url + '/hierarchy', json={'version': 1, 'reason': 'Employee edit attempt', 'people': []}).status_code == 403


def test_two_officers_head_projects_and_remarks(admin):
    url, people = setup(admin)
    people[2]['secondary_manager_id'] = people[1]['employee_id']
    people[2]['remarks'] = 'Area A maintenance'
    result=save(admin,url,people)
    assert result.status_code==200,result.text
    saved=result.json()['data']['people']
    member=next(p for p in saved if p['employee_id']==people[2]['employee_id'])
    assert member['secondary_manager_id']==people[1]['employee_id']
    assert member['remarks']=='Area A maintenance'
    content=admin.get(url+'/hierarchy/export/xlsx').content
    preview=admin.post(url+'/hierarchy/import',content=content)
    assert preview.status_code==200,preview.text
    imported=next(p for p in preview.json()['data']['people'] if p['employee_id']==people[2]['employee_id'])
    assert imported['secondary_manager_id']==people[1]['employee_id'] and imported['remarks']=='Area A maintenance'
    bad=[dict(p) for p in people];bad[1]['secondary_manager_id']=people[2]['employee_id']
    assert save(admin,url,bad).status_code==422
    bad=[dict(p) for p in people];bad[2]['secondary_manager_id']=people[0]['employee_id']
    assert save(admin,url,bad).status_code==422
    bad=[dict(p) for p in people];bad[1]['manager_id']=None
    assert save(admin,url,bad).status_code==422
    created=post(admin,BASE+'/structures',{'effective_from':'2026-01-01','reason':'Head selected first','head_employee_id':people[0]['employee_id']})
    chart=admin.get(BASE+'/structures/'+created['id']+'/hierarchy').json()['data']['people']
    assert len(chart)==1 and chart[0]['employee_id']==people[0]['employee_id'] and chart[0]['manager_id'] is None


def test_chart_only_structure_publishes_and_identifies_department_head(admin, db):
    """The Organisation Structure screen saves an employee chart without unit nodes."""
    from types import SimpleNamespace
    from sqlalchemy import select
    from app.models import OrganizationNode, User
    from app.services.reporting import headed_department
    org = db.scalar(select(User).where(User.email == 'admin@example.org')).organization_id
    plant = OrganizationNode(organization_id=org, kind='plant', code='CHART_PLANT', name='Chart Plant')
    db.add(plant); db.flush()
    department = OrganizationNode(organization_id=org, kind='department', code='CHART_DEPT', name='Chart Department', parent_id=plant.id)
    db.add(department); db.commit()
    head, member = [post(admin, '/api/v1/employees', employee('CH00' + str(i), plant_id=plant.id, department_id=department.id)) for i in range(2)]
    revision = lambda url: admin.get(url + '/hierarchy').json()['data']['version']

    empty = BASE + '/structures/' + post(admin, BASE + '/structures', {'effective_from': '2026-03-01', 'reason': 'Empty chart'})['id']
    for action in ['submit', 'approve']:
        post(admin, empty + '/actions/' + action, {'version': revision(empty), 'reason': 'Approve empty version'})
    refused = admin.post(empty + '/actions/publish', json={'version': revision(empty), 'reason': 'Publish empty version'})
    assert refused.status_code == 422, refused.text

    url = BASE + '/structures/' + post(admin, BASE + '/structures', {'effective_from': '2026-01-01', 'reason': 'Chart only'})['id']
    people = [{'employee_id': head['id'], 'manager_id': None, 'position': 'Head'},
              {'employee_id': member['id'], 'manager_id': head['id'], 'position': 'Engineer'}]
    assert save(admin, url, people).status_code == 200
    for action in ['submit', 'approve', 'publish']:
        post(admin, url + '/actions/' + action, {'version': revision(url), 'reason': 'Approve chart version'})
    assert admin.get(url).json()['data']['structure']['status'] == 'Published'

    db.expire_all()
    as_user = lambda person: SimpleNamespace(employee_id=person['id'], organization_id=org)
    assert headed_department(db, as_user(head))[1].id == department.id
    assert headed_department(db, as_user(member))[1] is None
