from test_performance import post, BASE
from test_foundation import employee


def publish(admin, effective_from, people):
    url = BASE + '/structures/' + post(admin, BASE + '/structures', {'effective_from': effective_from, 'reason': 'Deleted structure test'})['id']
    revision = lambda: admin.get(url + '/hierarchy').json()['data']['version']
    result = admin.put(url + '/hierarchy', json={'version': revision(), 'reason': 'Reporting lines', 'people': people})
    assert result.status_code == 200, result.text
    for action in ['submit', 'approve', 'publish']:
        post(admin, url + '/actions/' + action, {'version': admin.get(url).json()['data']['structure']['version'], 'reason': 'Structure ' + action})
    return url


def test_deleted_published_structure_no_longer_applies(admin, db):
    """Deleting a published version hid it from the list but it still drove reporting
    lines, and it blocked publishing a replacement on the same date."""
    from types import SimpleNamespace
    from sqlalchemy import select
    from app.models import User
    from app.services.reporting import published_context
    org = db.scalar(select(User).where(User.email == 'admin@example.org')).organization_id
    head, member = [post(admin, '/api/v1/employees', employee('DS00' + str(i))) for i in range(2)]
    people = [{'employee_id': head['id'], 'manager_id': None, 'position': 'Head'},
              {'employee_id': member['id'], 'manager_id': head['id'], 'position': 'Engineer'}]
    url = publish(admin, '2026-02-01', people)
    key = url.rsplit('/', 1)[1]
    who = SimpleNamespace(organization_id=org)
    db.expire_all()
    assert published_context(db, who)[0].id == key

    deleted = admin.request('DELETE', url, json={'version': admin.get(url).json()['data']['structure']['version'], 'reason': 'Remove demo version'})
    assert deleted.status_code == 200, deleted.text
    db.expire_all()
    current = published_context(db, who)[0]
    assert current is None or current.id != key

    replacement = publish(admin, '2026-02-01', people)
    db.expire_all()
    assert published_context(db, who)[0].id == replacement.rsplit('/', 1)[1]
