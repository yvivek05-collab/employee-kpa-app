import io
from openpyxl import Workbook, load_workbook
from sqlalchemy import select, func
from app.models import Employee, AuditLog, AssignmentHistory, UserRole

CSV = b"SAIL PL NO,RSP PL NO,NAME,DEPARTMENT,DESIGNATION,MOBILE NO\nIMP001,P001,Import Employee,,,0999999999\n"


def upload(client, body=CSV, endpoint="preview", token=None, filename="employees.csv"):
    params = {"filename": filename}
    headers = {"Content-Type": "application/octet-stream"}
    if token:
        headers["X-Import-Preview"] = token
    return client.post(
        "/api/v1/employee-import/" + endpoint,
        params=params,
        content=body,
        headers=headers,
    )


def test_preview_does_not_save_then_confirm_audits(admin, db):
    preview = upload(admin)
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["valid"] == 1 and data["invalid"] == 0
    assert db.scalar(select(func.count()).select_from(Employee)) == 0
    assert (
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "employee.create")
        )
        == 0
    )
    result = upload(admin, endpoint="confirm", token=data["preview_token"])
    assert result.json()["data"]["imported"] == 1, result.text
    assert db.scalar(select(func.count()).select_from(Employee)) == 1
    assert db.scalar(select(func.count()).select_from(AssignmentHistory)) == 1
    assert (
        db.scalar(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action == "employee.create")
        )
        == 1
    )
    assert (
        upload(admin, endpoint="confirm", token=data["preview_token"]).json()["data"][
            "imported"
        ]
        == 0
    )


def test_invalid_batch_is_atomic(admin, db):
    body = CSV + b"IMP002,P002,Other Employee,UNKNOWN,,\n"
    data = upload(admin, body).json()["data"]
    assert data["invalid"] == 1 and data["preview_token"] is None
    assert db.scalar(select(func.count()).select_from(Employee)) == 0


def test_changed_file_and_stale_preview(admin, db):
    token = upload(admin).json()["data"]["preview_token"]
    assert (
        upload(
            admin,
            CSV + b"IMP002,P002,Other Employee,,,\n",
            endpoint="confirm",
            token=token,
        ).status_code
        == 409
    )
    # Another administrator creates a row after preview; confirmation revalidates.
    admin.post(
        "/api/v1/employees",
        json={
            "employee_number": "IMP001",
            "full_name": "Existing employee",
            "email": "import1@example.org",
            "date_of_joining": "2025-01-01",
            "effective_from": "2025-01-01",
            "reason": "Created after preview",
        },
    )
    result = upload(admin, endpoint="confirm", token=token).json()["data"]
    assert result["imported"] == 0 and result["invalid"] == 1
    assert db.scalar(select(func.count()).select_from(Employee)) == 1


def test_excel_template_employee_only_fields(admin):
    response = admin.get("/api/v1/employee-import/template")
    book = load_workbook(io.BytesIO(response.content))
    assert [c.value for c in book["Employees"][1]] == [
        "SAIL Personal Number",
        "Employee Name",
        "DEPARTMENT",
        "DESIGNATION",
        "Email ID",
        "MOBILE NO",
    ]
    for i, value in enumerate(
        ["000123", "Excel Employee", None, None, "employee@example.org", "0999999999"], 1
    ):
        book["Employees"].cell(2, i, value)
    output = io.BytesIO()
    book.save(output)
    response = upload(admin, output.getvalue(), filename="employees.xlsx")
    assert response.status_code == 200, response.text
    assert response.json()["data"]["valid"] == 1
    assert response.json()["data"]["rows"][0]["employee_number"] == "000123"


def test_duplicates_references_and_formula(admin):
    response = upload(admin, CSV + b"IMP001,P002,Duplicate Employee,,,\n")
    assert response.json()["data"]["invalid"] == 1
    body = b"SAIL Personal ID,Employee Name,Plant ID,Email ID,Reviewing Officer SAIL ID\nIMP003,Third Employee,P003,three@example.org,FOREIGN\n"
    assert (
        upload(admin, body).status_code == 422
    )  # Officer columns belong to Structure, not employee imports.
    assert (
        upload(admin, CSV.replace(b"IMP001", b"=DANGEROUS()")).json()["data"]["invalid"]
        == 1
    )


def test_limits_headers_and_permissions(admin, db):
    assert upload(admin, b"garbage").status_code == 422
    assert upload(admin, b"bad", filename="list.exe").status_code == 422
    assert upload(admin, b"x" * (2 * 1024 * 1024 + 1)).status_code == 413
    assert upload(admin, endpoint="confirm", token="invalid").status_code == 409
    for grant in db.scalars(select(UserRole)):
        grant.scope = "self"
    db.commit()
    assert upload(admin).status_code == 403
    assert admin.get("/api/v1/employee-import/template").status_code == 403
    assert upload(admin, endpoint="confirm", token="invalid").status_code == 403


def test_table_columns_import_without_plant_numbers(admin, db):
    body = b"SAIL Personal Number,Employee Name,DEPARTMENT,DESIGNATION,MOBILE NO\nT001,First Employee,,,0123456789\nT002,Second Employee,,,0987654321\n"
    preview = upload(admin, body).json()["data"]
    assert preview["invalid"] == 0
    assert db.scalar(select(func.count()).select_from(Employee)) == 0
    result = upload(admin, body, endpoint="confirm", token=preview["preview_token"])
    assert result.json()["data"]["imported"] == 2, result.text


def test_missing_masters_preview_and_confirm(admin, db):
    from app.models import OrganizationNode
    body = b"SAIL Personal Number,Employee Name,DEPARTMENT,DESIGNATION,MOBILE NO\nNEW001,New Employee,Projects,Engineer,0123456789\nNEW002,Second Employee,Projects,Engineer,0987654321\n"
    params = {"filename": "employees.csv", "create_masters": True, "plant_name": "Test Plant"}
    preview = admin.post("/api/v1/employee-import/preview", params=params, content=body)
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["invalid"] == 0, data
    assert len(data["masters_to_create"]) == 3
    assert db.scalar(select(func.count()).select_from(OrganizationNode)) == 0
    assert db.scalar(select(func.count()).select_from(Employee)) == 0
    result = admin.post("/api/v1/employee-import/confirm", params=params, content=body, headers={"X-Import-Preview": data["preview_token"]})
    assert result.status_code == 200, result.text
    assert result.json()["data"]["imported"] == 2, result.text
    assert db.scalar(select(func.count()).select_from(OrganizationNode)) == 3
    assert db.scalar(select(func.count()).select_from(Employee)) == 2


def test_email_id_upload_persists(admin, db):
    body = b"SAIL Personal Number,Employee Name,Email ID\nEMAIL01,Email Employee,employee@example.org\n"
    preview = upload(admin, body).json()["data"]
    assert preview["valid"] == 1
    assert preview["rows"][0]["email"] == "employee@example.org"
    result = upload(admin, body, endpoint="confirm", token=preview["preview_token"]).json()["data"]
    assert result["imported"] == 1
    assert db.scalar(select(Employee).where(Employee.employee_number == "EMAIL01")).email == "employee@example.org"
