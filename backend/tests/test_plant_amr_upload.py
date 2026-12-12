from io import BytesIO
from openpyxl import load_workbook
from test_performance import post

def test_plant_upload_template_and_partial_duplicate(admin):
    plant = post(admin, "/api/v1/organization-nodes", {"kind":"plant","code":"UP", "name":"Upload Plant"})
    post(admin, "/api/v1/organization-nodes", {"kind":"department","code":"UD","name":"Upload Dept","parent_id":plant["id"]})
    base = "/api/v1/monitoring/projects/"
    template = admin.get("/api/v1/monitoring/admin/plant-upload-template")
    assert template.status_code == 200
    wb = load_workbook(BytesIO(template.content))
    ws = wb.active
    assert ws.cell(1, 5).value == 'Executing agency'
    assert ws.cell(1, 11).value == 'Gross cost (₹ Cr)'
    ws.append(["Upload project","UD","AT001","2025-01-01","Agency","2025-01-01",2,"Months",None,None,12.5])
    ws.append(["Upload project","UD","AT002","2025-01-01","Agency","2025-01-01",2,"Months",None,None,15])
    data = BytesIO(); wb.save(data)
    result = admin.post("/api/v1/monitoring/admin/plant-upload", content=data.getvalue())
    assert result.status_code == 200, result.text
    assert result.json()["data"]["imported"] == 1
    assert result.json()["data"]["rejected"][0]["row"] == 3

    # Existing downloaded templates remain valid after the heading is renamed.
    ws.cell(1, 5).value = 'Name of party'
    ws.delete_rows(3)
    ws.cell(2, 1).value = 'Legacy template project'
    ws.cell(2, 3).value = 'AT003'
    data = BytesIO(); wb.save(data)
    result = admin.post("/api/v1/monitoring/admin/plant-upload", content=data.getvalue())
    assert result.status_code == 200, result.text


def test_plant_upload_minimal_rows_and_duplicate_at_are_reported(admin, db):
    from openpyxl import Workbook
    from sqlalchemy import select
    from app.models import Project
    wb = Workbook(); ws = wb.active
    ws.append(['Project name', 'Gross cost (₹ Cr)', 'A/T number'])
    ws.append(['Minimal project', 7.5, 'AT-123'])
    data = BytesIO(); wb.save(data)
    result = admin.post('/api/v1/monitoring/admin/plant-upload', content=data.getvalue())
    assert result.status_code == 200, result.text
    assert result.json()['data']['warnings'][0]['project'] == 'Minimal project'
    project = db.scalar(select(Project).where(Project.name == 'Minimal project'))
    assert float(project.project_value) == 75000000 and project.department_id is None and project.start_date is None

    ws.append(['Another project', 3, 'at-123'])
    ws.cell(2, 1).value = 'First new project'; ws.cell(2, 3).value = 'AT-new'
    data = BytesIO(); wb.save(data)
    result = admin.post('/api/v1/monitoring/admin/plant-upload', content=data.getvalue())
    assert result.status_code == 200, result.text
    assert result.json()['data']['imported'] == 1
    assert 'A/T number' in result.json()['data']['rejected'][0]['reason']
    db.expire_all()
    assert db.scalar(select(Project).where(Project.name == 'First new project')) is not None
    assert db.scalar(select(Project).where(Project.name == 'Another project')) is None


def test_plant_upload_requires_name_and_gross_cost(admin):
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(['Project name', 'Gross cost'])
    ws.append(['Missing cost', None])
    data = BytesIO(); wb.save(data)
    result = admin.post('/api/v1/monitoring/admin/plant-upload', content=data.getvalue())
    assert result.status_code == 200 and result.json()['data']['imported'] == 0
    assert 'gross cost is required' in result.json()['data']['rejected'][0]['reason'].lower()
    ws.cell(2, 1).value = None; ws.cell(2, 2).value = 0
    data = BytesIO(); wb.save(data)
    result = admin.post('/api/v1/monitoring/admin/plant-upload', content=data.getvalue())
    assert result.status_code == 200 and result.json()['data']['imported'] == 0
    assert result.json()['data']['rejected'][0]['row'] == 2


def test_plant_upload_keeps_valid_rows_around_invalid_rows(admin, db):
    from openpyxl import Workbook
    from sqlalchemy import select
    from app.models import Project
    wb = Workbook(); ws = wb.active
    ws.append(['Project name', 'Gross cost', 'Department code', 'A/T number'])
    ws.append(['Good before', 1, None, 'A-1'])
    ws.append(['Invalid department', 2, 'NOT-A-DEPARTMENT', 'A-2'])
    ws.append(['  GOOD BEFORE  ', 3, None, 'A-3'])
    ws.append(['Duplicate AT', 4, None, 'a-1'])
    ws.append(['Missing cost', None, None, 'A-5'])
    ws.append(['Good after', 6, None, 'A-6'])
    data = BytesIO(); wb.save(data)
    result = admin.post('/api/v1/monitoring/admin/plant-upload', content=data.getvalue())
    assert result.status_code == 200, result.text
    payload = result.json()['data']
    assert payload['imported'] == 2
    assert [r['row'] for r in payload['rejected']] == [3, 4, 5, 6]
    assert [r['project'].strip() for r in payload['rejected']] == ['Invalid department', 'GOOD BEFORE', 'Duplicate AT', 'Missing cost']
    db.expire_all()
    names = set(db.scalars(select(Project.name).where(Project.name.in_(['Good before', 'Good after', 'Invalid department', 'Duplicate AT']))))
    assert names == {'Good before', 'Good after'}


def test_plant_upload_rolls_back_only_the_failed_row(admin, db, monkeypatch):
    from openpyxl import Workbook
    from sqlalchemy import select
    from fastapi import HTTPException
    from app.models import Project
    from app.api.v1 import monitoring

    create = monitoring.quick_project
    def fail_after_insert(body, request, a, session):
        result = create(body, request, a, session)
        if body.name == 'Fail after insert':
            raise HTTPException(422, 'Example row failure')
        return result
    monkeypatch.setattr(monitoring, 'quick_project', fail_after_insert)
    wb = Workbook(); ws = wb.active
    ws.append(['Project name', 'Gross cost'])
    ws.append(['Before failure', 1])
    ws.append(['Fail after insert', 2])
    ws.append(['After failure', 3])
    data = BytesIO(); wb.save(data)
    result = admin.post('/api/v1/monitoring/admin/plant-upload', content=data.getvalue())
    assert result.status_code == 200, result.text
    assert result.json()['data']['imported'] == 2
    assert result.json()['data']['rejected'][0]['reason'] == 'Example row failure'
    db.expire_all()
    names = set(db.scalars(select(Project.name).where(Project.name.in_(['Before failure', 'Fail after insert', 'After failure']))))
    assert names == {'Before failure', 'After failure'}
