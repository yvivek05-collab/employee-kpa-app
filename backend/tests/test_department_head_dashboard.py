from datetime import date
from sqlalchemy import select

from app.models import Employee, OrganizationLevelType, OrganizationNode, Role, StructureVersion, NodeVersion, User
from test_foundation import employee


def test_department_head_dashboard_uses_published_structure(admin, db, client):
    administrator = db.scalar(select(User).where(User.email == 'admin@example.org'))
    org = administrator.organization_id
    plant = OrganizationNode(organization_id=org, kind='plant', code='HOD_PLANT', name='Test Plant')
    db.add(plant); db.flush()
    department = OrganizationNode(organization_id=org, kind='department', code='HOD_DEPT', name='Projects', parent_id=plant.id)
    other = OrganizationNode(organization_id=org, kind='department', code='OTHER_DEPT', name='Operations', parent_id=plant.id)
    # Commit before calling the API: an open transaction here would block the API's
    # organisation row lock on PostgreSQL (SQLite has no row locks, so it never showed).
    db.add_all([department, other]); db.commit()
    head = admin.post('/api/v1/employees', json=employee('HOD001', plant_id=plant.id, department_id=department.id)).json()['data']
    colleague = admin.post('/api/v1/employees', json=employee('HOD002', plant_id=plant.id, department_id=department.id)).json()['data']
    admin.post('/api/v1/employees', json=employee('OTHER001', plant_id=plant.id, department_id=other.id))
    role = db.scalar(select(Role).where(Role.name == 'Department Head'))
    created = admin.post('/api/v1/accounts', json={
        'employee_id': head['id'], 'password': 'TestPassword!123',
        'role_id': role.id, 'scope': 'department',
    })
    assert created.status_code == 201, created.text
    level = OrganizationLevelType(organization_id=org, code='DEPT', name='Department', level_order=2)
    db.add(level); db.flush()
    version = StructureVersion(organization_id=org, number=1, effective_from=date.today(), reason='Department dashboard test', status='Published')
    db.add(version); db.flush()
    db.add(NodeVersion(structure_id=version.id, code=department.code, name=department.name,
                       type_id=level.id, type_name='Department', head_id=head['id'], effective_from=date.today()))
    db.commit()
    login = client.post('/api/v1/auth/login', json={'identifier': 'HOD001', 'password': 'TestPassword!123'})
    assert login.status_code == 200, login.text
    client.headers['Authorization'] = 'Bearer ' + login.json()['data']['access_token']
    assert client.get('/api/v1/auth/me').json()['data']['department_head'] is True
    response = client.get('/api/v1/performance/workflow/department-head/dashboard')
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert result['department']['name'] == 'Projects'
    assert result['employees'] == 2
    assert result['total_kpas'] == 0
