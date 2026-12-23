from io import BytesIO
from openpyxl import load_workbook


def test_capex_spreadsheet_round_trip_and_stale_file(admin):
    base = "/api/v1/monitoring/capex/plans"
    created = admin.post(base, json={"fy":"2026-27", "plan_type":"BE"})
    assert created.status_code == 201, created.text
    plan_id = created.json()["data"]["plan"]["id"]
    path = f"{base}/{plan_id}"
    sheet_response = admin.get(path + "/spreadsheet")
    assert sheet_response.status_code == 200
    workbook = load_workbook(BytesIO(sheet_response.content))
    sheet = workbook["CAPEX plan"]
    # A scheme without children is an editable leaf.
    sheet["D2"] = 7.5
    output = BytesIO()
    workbook.save(output)
    uploaded = admin.post(path + "/spreadsheet", content=output.getvalue(), headers={"content-type":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"})
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["data"]["rows"][0]["months"][0] == 7.5
    assert admin.post(path + "/spreadsheet", content=output.getvalue()).status_code == 409
