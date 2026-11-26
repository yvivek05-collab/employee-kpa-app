from sqlalchemy import select
from app.models import Employee
from test_performance import post


def test_six_details_infer_plant_preserve_hidden_fields_and_allow_number_login(
    admin, db
):
    plant = post(
        admin,
        "/api/v1/organization-nodes",
        {"kind": "plant", "code": "RSP", "name": "Rourkela Steel Plant"},
    )
    department = post(
        admin,
        "/api/v1/organization-nodes",
        {
            "kind": "department",
            "code": "STEEL",
            "name": "Steel Making",
            "parent_id": plant["id"],
        },
    )
    designation = post(
        admin,
        "/api/v1/organization-nodes",
        {"kind": "designation", "code": "ENGINEER", "name": "Engineer"},
    )
    payload = {
        "employee_number": "000123",
        "plant_employee_id": "000789",
        "full_name": "Test Employee",
        "department_id": department["id"],
        "designation_id": designation["id"],
        "mobile": "0987654321",
    }
    employee = post(admin, "/api/v1/employees", payload)
    assert employee["email"] is None and employee["plant_id"] == plant["id"]
    listed = admin.get("/api/v1/employees?search=000123").json()["data"]["items"][0]
    assert (
        listed["department_name"] == "Steel Making"
        and listed["designation_name"] == "Engineer"
    )
    changed = admin.put(
        "/api/v1/employees/" + employee["id"],
        json={**payload, "mobile": "0123456789", "version": employee["version"]},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["email"] is None
    role = next(
        r for r in admin.get("/api/v1/roles").json()["data"] if r["name"] == "Employee"
    )
    post(
        admin,
        "/api/v1/accounts",
        {
            "employee_id": employee["id"],
            "role_id": role["id"],
            "scope": "self",
            "password": "TestPassword!123",
        },
    )
    login = post(
        admin,
        "/api/v1/auth/login",
        {"identifier": "000123", "password": "TestPassword!123"},
    )
    assert login["access_token"]


def test_six_column_import_resolves_department_designation_without_email(admin, db):
    from test_employee_import import upload

    plant = post(
        admin,
        "/api/v1/organization-nodes",
        {"kind": "plant", "code": "RSP", "name": "Rourkela Steel Plant"},
    )
    department = post(
        admin,
        "/api/v1/organization-nodes",
        {
            "kind": "department",
            "code": "STEEL",
            "name": "Steel Making",
            "parent_id": plant["id"],
        },
    )
    designation = post(
        admin,
        "/api/v1/organization-nodes",
        {"kind": "designation", "code": "ENG", "name": "Engineer"},
    )
    body = b"SAIL PL NO,RSP PL NO,NAME,DEPARTMENT,DESIGNATION,MOBILE NO\nIMPORT01,LOCAL01,Import One,STEEL,Engineer,0987654321\nIMPORT02,LOCAL02,Import Two,Steel Making,ENG,0123456789\n"
    preview = upload(admin, body).json()["data"]
    assert preview["valid"] == 2, preview
    result = upload(
        admin, body, endpoint="confirm", token=preview["preview_token"]
    ).json()["data"]
    assert result["imported"] == 2, result
    employees = db.scalars(select(Employee)).all()
    assert len(employees) == 2
    assert all(
        e.email is None
        and e.department_id == department["id"]
        and e.designation_id == designation["id"]
        and e.plant_id == plant["id"]
        for e in employees
    )
