from io import BytesIO
from openpyxl import load_workbook
from test_performance import post

def test_plant_upload_template_and_atomic_duplicate(admin):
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
    assert result.status_code == 422 and "Row 3" in result.text
    ws.delete_rows(3); data = BytesIO(); wb.save(data)
    result = admin.post("/api/v1/monitoring/admin/plant-upload", content=data.getvalue())
    assert result.status_code == 200, result.text
    assert result.json()["data"]["imported"] == 1

    # Existing downloaded templates remain valid after the heading is renamed.
    ws.cell(1, 5).value = 'Name of party'
    ws.cell(2, 1).value = 'Legacy template project'
    ws.cell(2, 3).value = 'AT003'
    data = BytesIO(); wb.save(data)
    result = admin.post("/api/v1/monitoring/admin/plant-upload", content=data.getvalue())
    assert result.status_code == 200, result.text


def test_plant_upload_minimal_rows_and_duplicate_at_are_atomic(admin, db):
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
    assert result.status_code == 422 and 'A/T number' in result.text
    db.expire_all()
    assert db.scalar(select(Project).where(Project.name == 'First new project')) is None


def test_plant_upload_requires_name_and_gross_cost(admin):
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active
    ws.append(['Project name', 'Gross cost'])
    ws.append(['Missing cost', None])
    data = BytesIO(); wb.save(data)
    result = admin.post('/api/v1/monitoring/admin/plant-upload', content=data.getvalue())
    assert result.status_code == 422 and 'gross cost is required' in result.text
    ws.cell(2, 1).value = None; ws.cell(2, 2).value = 0
    data = BytesIO(); wb.save(data)
    result = admin.post('/api/v1/monitoring/admin/plant-upload', content=data.getvalue())
    assert result.status_code == 422
