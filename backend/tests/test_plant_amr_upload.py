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
    ws.append(["Upload project","UD","AT001","2025-01-01","Agency","2025-01-01",2,"Months",None,None])
    ws.append(["Upload project","UD","AT002","2025-01-01","Agency","2025-01-01",2,"Months",None,None])
    data = BytesIO(); wb.save(data)
    result = admin.post("/api/v1/monitoring/admin/plant-upload", content=data.getvalue())
    assert result.status_code == 422 and "Row 3" in result.text
    ws.delete_rows(3); data = BytesIO(); wb.save(data)
    result = admin.post("/api/v1/monitoring/admin/plant-upload", content=data.getvalue())
    assert result.status_code == 200, result.text
    assert result.json()["data"]["imported"] == 1
