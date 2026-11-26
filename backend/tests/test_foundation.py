from conftest import account_for
from datetime import timedelta
from sqlalchemy import select
from app.models import (
    User,
    UserRole,
    Role,
    Organization,
    Employee,
    AuditLog,
    PasswordReset,
)
from app.core.security import hash_password, digest
from app.db.base import utcnow


def employee(number="E001", **kwargs):
    return {
        "employee_number": number,
        "full_name": "Asha Sharma",
        "email": number.lower() + "@example.org",
        "date_of_joining": "2025-01-01",
        "effective_from": "2025-01-01",
        "reason": "Initial assignment",
        **kwargs,
    }


def test_auth_login_logout_and_csrf(client):
    assert client.get("/api/v1/employees").status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login",
            headers={"Origin": "https://evil.example"},
            json={"identifier": "admin@example.org", "password": "TestPassword!123"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "admin@example.org", "password": "wrong"},
        ).status_code
        == 401
    )
    result = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admin@example.org", "password": "TestPassword!123"},
    )
    token = result.json()["data"]["access_token"]
    client.headers["Authorization"] = "Bearer " + token
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_refresh_rotation_and_reuse_revokes_session(admin):
    old_cookie = admin.cookies.get("kpa_refresh")
    response = admin.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    admin.headers["Authorization"] = "Bearer " + response.json()["data"]["access_token"]
    admin.cookies.clear()
    admin.cookies.set("kpa_refresh", old_cookie, path="/api/v1/auth")
    assert admin.post("/api/v1/auth/refresh").status_code == 401
    assert admin.get("/api/v1/auth/me").status_code == 401


def test_employee_unique_and_audited(admin, db):
    result = admin.post("/api/v1/employees", json=employee())
    assert result.status_code == 201, result.text
    assert admin.post("/api/v1/employees", json=employee()).status_code == 409
    logs = db.scalars(
        select(AuditLog).where(AuditLog.action == "employee.create")
    ).all()
    assert len(logs) == 1
    assert logs[0].new_value["employee_number"] == "E001"
    assert admin.get("/api/v1/employees?page_size=101").status_code == 422


def test_employee_stale_and_history(admin):
    manager = admin.post("/api/v1/employees", json=employee("M001")).json()["data"]
    row = admin.post("/api/v1/employees", json=employee()).json()["data"]
    payload = employee(
        version=row["version"],
        effective_from="2025-02-01",
        reporting_officer_id=manager["id"],
        reason="Manager transfer",
    )
    result = admin.put("/api/v1/employees/" + row["id"], json=payload)
    assert result.status_code == 200, result.text
    assert admin.put("/api/v1/employees/" + row["id"], json=payload).status_code == 409
    history = admin.get("/api/v1/employees/" + row["id"] + "/history").json()["data"][
        "items"
    ]
    assert len(history) == 2
    assert history[0]["effective_to"] == "2025-01-31"
    payload = employee(
        "M001",
        version=manager["version"],
        effective_from="2025-03-01",
        reporting_officer_id=row["id"],
    )
    assert (
        admin.put("/api/v1/employees/" + manager["id"], json=payload).status_code == 422
    )


def test_scoped_access_and_no_privilege_amplification(admin, db):
    own = admin.post("/api/v1/employees", json=employee()).json()["data"]
    other = admin.post("/api/v1/employees", json=employee("E002")).json()["data"]
    roles = admin.get("/api/v1/roles").json()["data"]
    role = next(r for r in roles if r["name"] == "Employee")
    assert (
        admin.post(
            "/api/v1/accounts",
            json={
                "employee_id": own["id"],
                "password": "TestPassword!123",
                "role_id": role["id"],
                "scope": "self",
            },
        ).status_code
        == 201
    )
    token = admin.post(
        "/api/v1/auth/login",
        json={"identifier": "E001", "password": "TestPassword!123"},
    ).json()["data"]["access_token"]
    admin.headers["Authorization"] = "Bearer " + token
    assert admin.get("/api/v1/employees").status_code == 403
    assert admin.get("/api/v1/employees/" + other["id"]).status_code == 403
    assert admin.get("/api/v1/employees/" + other["id"] + "/history").status_code == 403
    assert admin.post("/api/v1/employees", json=employee("E003")).status_code == 403
    assert admin.get("/api/v1/audit-logs").status_code == 403


def test_cross_organization_isolation(admin, db):
    foreign = Organization(code="OTHER", name="Other Organization")
    db.add(foreign)
    db.flush()
    row = Employee(
        organization_id=foreign.id,
        employee_number="SECRET",
        full_name="Private Employee",
        email="private@example.org",
        date_of_joining=utcnow().date(),
    )
    db.add(row)
    db.commit()
    assert admin.get("/api/v1/employees/" + row.id).status_code == 404
    assert admin.get("/api/v1/employees?search=Private").json()["data"]["total"] == 0


def test_organization_hierarchy(admin):
    result = admin.post(
        "/api/v1/organization-nodes",
        json={"kind": "department", "code": "ENG", "name": "Engineering"},
    )
    assert result.status_code == 422
    plant = admin.post(
        "/api/v1/organization-nodes",
        json={"kind": "plant", "code": "HQ", "name": "Head Office"},
    ).json()["data"]
    result = admin.post(
        "/api/v1/organization-nodes",
        json={
            "kind": "department",
            "code": "ENG",
            "name": "Engineering",
            "parent_id": plant["id"],
        },
    )
    assert result.status_code == 201
    assert (
        admin.post(
            "/api/v1/employees",
            json=employee(department_id=result.json()["data"]["id"]),
        ).status_code
        == 422
    )


def test_custom_cycle_periods_and_lock(admin):
    payload = {
        "name": "Calendar 2026",
        "start_date": "2026-01-15",
        "end_date": "2026-12-31",
        "deadline_day": 7,
        "grace_days": 2,
    }
    result = admin.post("/api/v1/appraisal-cycles", json=payload)
    assert result.status_code == 201, result.text
    cycle = result.json()["data"]
    periods = admin.get("/api/v1/appraisal-cycles/" + cycle["id"] + "/periods").json()[
        "data"
    ]
    assert len(periods) == 12
    assert periods[0]["start_date"] == "2026-01-15"
    assert periods[0]["submission_deadline"] == "2026-02-07"
    result = admin.put(
        "/api/v1/appraisal-cycles/" + cycle["id"],
        json={**payload, "status": "Open", "version": cycle["version"]},
    )
    assert result.status_code == 200, result.text
    version = result.json()["data"]["version"]
    assert (
        admin.put(
            "/api/v1/appraisal-cycles/" + cycle["id"],
            json={**payload, "name": "Changed", "status": "Open", "version": version},
        ).status_code
        == 409
    )
    assert (
        admin.put(
            "/api/v1/appraisal-cycles/" + cycle["id"],
            json={**payload, "status": "Draft", "version": version},
        ).status_code
        == 409
    )


def test_password_change_revokes_sessions(admin):
    assert (
        admin.post(
            "/api/v1/auth/change-password",
            json={"current_password": "wrong", "password": "NewPassword1!abc"},
        ).status_code
        == 400
    )
    # Short passwords are rejected on change, matching the reset policy.
    assert (
        admin.post(
            "/api/v1/auth/change-password",
            json={"current_password": "TestPassword!123", "password": "New1!abc"},
        ).status_code
        == 422
    )
    assert (
        admin.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": "TestPassword!123",
                "password": "NewPassword1!abc",
            },
        ).status_code
        == 200
    )
    assert admin.get("/api/v1/auth/me").status_code == 401


def test_reset_single_use(admin, db):
    user = db.scalar(select(User).where(User.email == "admin@example.org"))
    raw = "test-reset-token-long-enough-for-validation"
    db.add(
        PasswordReset(
            user_id=user.id,
            digest=digest(raw),
            expires_at=utcnow() + timedelta(minutes=30),
        )
    )
    db.commit()
    assert (
        admin.post(
            "/api/v1/auth/reset-password",
            json={"token": raw, "password": "NewPassword!123"},
        ).status_code
        == 200
    )
    assert (
        admin.post(
            "/api/v1/auth/reset-password",
            json={"token": raw, "password": "AnotherPassword!123"},
        ).status_code
        == 400
    )
    assert admin.get("/api/v1/auth/me").status_code == 401


def test_login_throttling_and_redaction(client):
    for _ in range(5):
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"identifier": "nobody@example.org", "password": "wrong"},
            ).status_code
            in (401, 428)  # from the 4th try a security check (CAPTCHA) is also asked for
        )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "nobody@example.org", "password": "wrong"},
        ).status_code
        == 429
    )
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": "secret", "password": "TOP-SECRET"},
    )
    assert "TOP-SECRET" not in response.text


def test_permission_scopes_do_not_amplify(admin, db):
    from app.models import Permission, RolePermission
    from app.core.permissions import scopes

    own = admin.post("/api/v1/employees", json=employee()).json()["data"]
    user = account_for(db,
        email="limited@example.org",
        full_name="Limited reader",
        organization_id=own["organization_id"],
        employee_id=own["id"],
        password_hash=hash_password("TestPassword!123"),
    )
    db.add(user)
    db.flush()
    read = Role(name="WideReader")
    edit = Role(name="NarrowEditor")
    db.add_all([read, edit])
    db.flush()
    for role, code in [(read, "employee.view"), (edit, "employee.edit")]:
        permission = db.scalar(select(Permission).where(Permission.code == code))
        db.add(RolePermission(role_id=role.id, permission_id=permission.id))
    db.add_all(
        [
            UserRole(user_id=user.id, role_id=read.id, scope="organization"),
            UserRole(user_id=user.id, role_id=edit.id, scope="self"),
        ]
    )
    db.commit()
    db.expire_all()
    user = db.get(User, user.id)
    assert scopes(user, "employee.view") == {"organization"}
    assert scopes(user, "employee.edit") == {"self"}
    token = admin.post(
        "/api/v1/auth/login",
        json={"identifier": user.email, "password": "TestPassword!123"},
    ).json()["data"]["access_token"]
    admin.headers["Authorization"] = "Bearer " + token
    assert (
        admin.put(
            "/api/v1/employees/" + own["id"], json=employee(version=1)
        ).status_code
        == 403
    )


def test_inactive_organization_revokes_access(admin, db):
    org = db.scalar(select(Organization).where(Organization.code == "DEMO"))
    org.is_active = False
    db.commit()
    assert admin.get("/api/v1/auth/me").status_code == 401
    assert admin.post("/api/v1/auth/refresh").status_code == 401
    assert (
        admin.post(
            "/api/v1/auth/login",
            json={"identifier": "admin@example.org", "password": "TestPassword!123"},
        ).status_code
        == 403  # correct password: the company's status is explained instead of "invalid"
    )


def test_admin_alias_uses_existing_account_and_password(client):
    for identifier in ["Admin", "ADMIN", "admin", "admin@example.org"]:
        response = client.post(
            "/api/v1/auth/login",
            json={"identifier": identifier, "password": "TestPassword!123"},
        )
        assert response.status_code == 200, response.text
        profile = client.get(
            "/api/v1/auth/me",
            headers={
                "Authorization": "Bearer " + response.json()["data"]["access_token"]
            },
        )
        assert profile.json()["data"]["email"] == "admin@example.org"
    assert (
        client.post(
            "/api/v1/auth/login", json={"identifier": "Admin", "password": "wrong"}
        ).status_code
        == 401
    )


def test_admin_alias_shares_email_throttle(client):
    for identifier in [
        "Admin",
        "admin@example.org",
        "ADMIN",
        "admin@example.org",
        "admin",
    ]:
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"identifier": identifier, "password": "wrong"},
            ).status_code
            in (401, 428)
        )
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"identifier": "Admin", "password": "TestPassword!123"},
        ).status_code
        == 429
    )


def test_six_employee_details_preserve_existing_fields(admin, db):
    manager = admin.post(
        "/api/v1/employees",
        json={
            "employee_number": "SAIL001",
            "plant_employee_id": "00001",
            "email": "boss@example.org",
            "mobile": "0999999999",
        },
    ).json()["data"]
    payload = {
        "employee_number": "SAIL002",
        "plant_employee_id": "00002",
        "reporting_officer_sail_id": "SAIL001",
        "reviewing_officer_sail_id": "SAIL001",
        "email": "worker@example.org",
        "mobile": "0888888888",
    }
    response = admin.post("/api/v1/employees", json=payload)
    assert response.status_code == 201, response.text
    employee = response.json()["data"]
    assert employee["full_name"] is None and employee["date_of_joining"] is None
    assert employee["plant_id"] is None and employee["plant_employee_id"] == "00002"
    detail = admin.get("/api/v1/employees/" + employee["id"]).json()["data"]
    assert detail["reviewing_officer_sail_id"] == "SAIL001"
    assert detail["reporting_officer_sail_id"] == "SAIL001"
    payload.update(version=employee["version"], mobile="0777777777")
    assert (
        admin.put("/api/v1/employees/" + employee["id"], json=payload).status_code
        == 200
    )
    original = admin.post(
        "/api/v1/employees", json=globals()["employee"]("LEGACY")
    ).json()["data"]
    update = {
        "employee_number": "LEGACY",
        "plant_employee_id": "003",
        "email": original["email"],
        "version": original["version"],
    }
    response = admin.put("/api/v1/employees/" + original["id"], json=update)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["full_name"] == original["full_name"]
    assert response.json()["data"]["date_of_joining"] == original["date_of_joining"]


def test_local_plant_id_unique_and_officer_validation(admin):
    payload = {
        "employee_number": "S1",
        "plant_employee_id": "0001",
        "email": "first@example.org",
    }
    assert admin.post("/api/v1/employees", json=payload).status_code == 201
    assert (
        admin.post(
            "/api/v1/employees",
            json={**payload, "employee_number": "S2", "email": "second@example.org"},
        ).status_code
        == 409
    )
    assert (
        admin.post(
            "/api/v1/employees",
            json={
                **payload,
                "employee_number": "S3",
                "plant_employee_id": "0003",
                "email": "third@example.org",
                "reviewing_officer_sail_id": "MISSING",
            },
        ).status_code
        == 422
    )


def test_employee_delete_revokes_account_preserves_history(admin, db):
    row = admin.post(
        "/api/v1/employees",
        json={
            "employee_number": "DEL001",
            "full_name": "Delete Test Employee",
            "plant_employee_id": "D001",
            "email": "delete@example.org",
        },
    ).json()["data"]
    assert row["full_name"] == "Delete Test Employee"
    role = next(
        r for r in admin.get("/api/v1/roles").json()["data"] if r["name"] == "Employee"
    )
    admin.post(
        "/api/v1/accounts",
        json={
            "employee_id": row["id"],
            "role_id": role["id"],
            "scope": "self",
            "password": "TestPassword!123",
        },
    )
    employee_token = admin.post(
        "/api/v1/auth/login",
        json={"identifier": "DEL001", "password": "TestPassword!123"},
    ).json()["data"]["access_token"]
    response = admin.request(
        "DELETE",
        "/api/v1/employees/" + row["id"],
        json={"version": row["version"], "reason": "Duplicate test record"},
    )
    assert response.status_code == 200, response.text
    assert admin.get("/api/v1/employees?search=DEL001").json()["data"]["total"] == 0
    assert admin.get("/api/v1/employees/" + row["id"]).status_code == 404
    assert (
        admin.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer " + employee_token}
        ).status_code
        == 401
    )
    db.expire_all()
    assert db.get(Employee, row["id"]).deleted_at is not None
    assert (
        db.scalar(
            select(AuditLog).where(AuditLog.action == "employee.delete")
        ).new_value["reason"]
        == "Duplicate test record"
    )
    from app.models import AssignmentHistory

    assert (
        db.scalar(
            select(AssignmentHistory).where(AssignmentHistory.employee_id == row["id"])
        )
        is not None
    )
    assert (
        admin.put(
            "/api/v1/employees/" + row["id"], json=employee("DEL001", version=2)
        ).status_code
        == 404
    )


def test_delete_requires_permission_scope_reason_and_current_version(admin, db):
    row = admin.post("/api/v1/employees", json=employee("DELETE")).json()["data"]
    url = "/api/v1/employees/" + row["id"]
    assert (
        admin.request(
            "DELETE", url, json={"version": 99, "reason": "Stale delete"}
        ).status_code
        == 409
    )
    assert (
        admin.request("DELETE", url, json={"version": 1, "reason": ""}).status_code
        == 422
    )
    foreign = Organization(code="FOREIGNDEL", name="Foreign organization")
    db.add(foreign)
    db.flush()
    other = Employee(
        organization_id=foreign.id,
        employee_number="F001",
        full_name="Other",
        email="otherdel@example.org",
        date_of_joining=utcnow().date(),
    )
    db.add(other)
    db.commit()
    assert (
        admin.request(
            "DELETE",
            "/api/v1/employees/" + other.id,
            json={"version": 1, "reason": "Not allowed"},
        ).status_code
        == 404
    )
    for grant in db.scalars(select(UserRole)):
        grant.scope = "self"
    db.commit()
    assert (
        admin.request(
            "DELETE", url, json={"version": 1, "reason": "Not allowed"}
        ).status_code
        == 403
    )
