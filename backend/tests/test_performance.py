from datetime import date
from sqlalchemy import select
from app.models import Organization, BusinessRole, EmployeeKpaPlan, MonthlyPerformance
from test_foundation import employee

BASE = "/api/v1/performance"


def post(client, path, data):
    response = client.post(path, json=data)
    assert response.status_code in (200, 201), response.text
    return response.json()["data"]


def fixture_flow(admin):
    day = date.today()
    start = day.replace(day=1)
    end = day.replace(day=28)
    e1 = post(admin, "/api/v1/employees", employee("P001"))
    e2 = post(admin, "/api/v1/employees", employee("P002"))
    unit = next(
        r
        for r in admin.get(BASE + "/units").json()["data"]["items"]
        if r["code"] == "NOS"
    )
    kpa = post(
        admin,
        BASE + "/directory",
        {
            "code": "KPA01",
            "name": "Monthly output",
            "unit_id": unit["id"],
            "evidence_required": True,
        },
    )
    # Roles are created only in Users & Roles; the KPA role list mirrors them.
    assert admin.post(BASE + "/roles", json={"code": "ENGINEER", "name": "Process Engineer"}).status_code == 422
    post(admin, BASE + "/workflow/security/roles", {"name": "Process Engineer"})
    role = next(
        r
        for r in admin.get(BASE + "/roles").json()["data"]["items"]
        if r["name"] == "Process Engineer"
    )
    mapping = post(
        admin, BASE + "/mappings", {"role_id": role["id"], "kpa_id": kpa["id"]}
    )
    for e in [e1, e2]:
        post(
            admin,
            BASE + "/role-assignments",
            {
                "employee_id": e["id"],
                "role_id": role["id"],
                "effective_from": str(start),
                "reason": "Initial role allocation",
            },
        )
    plans = admin.get(BASE + "/plans").json()["data"]["items"]
    cycle = post(
        admin,
        "/api/v1/appraisal-cycles",
        {"name": "Performance test", "start_date": str(start), "end_date": str(end)},
    )
    periods = admin.get(BASE + "/cycles").json()["data"][0]["periods"]
    for p in plans:
        post(
            admin,
            BASE + "/targets",
            {
                "plan_id": p["id"],
                "period_id": periods[0]["id"],
                "value": "10",
                "reason": "Monthly production plan",
            },
        )
    response = admin.put(
        "/api/v1/appraisal-cycles/" + cycle["id"],
        json={
            "name": cycle["name"],
            "start_date": str(start),
            "end_date": str(end),
            "status": "Open",
            "version": cycle["version"],
        },
    )
    assert response.status_code == 200, response.text
    return e1, e2, role, kpa, mapping, plans, periods[0]


def employee_login(admin, e):
    role = next(
        r for r in admin.get("/api/v1/roles").json()["data"] if r["name"] == "Employee"
    )
    post(
        admin,
        "/api/v1/accounts",
        {
            "employee_id": e["id"],
            "password": "TestPassword!123",
            "role_id": role["id"],
            "scope": "self",
        },
    )
    result = post(
        admin,
        "/api/v1/auth/login",
        {"identifier": e["employee_number"], "password": "TestPassword!123"},
    )
    admin.headers["Authorization"] = "Bearer " + result["access_token"]


def test_automatic_plan_monthly_evidence_and_employee_isolation(admin):
    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    own = next(p for p in plans if p["employee_id"] == e1["id"])
    other = next(p for p in plans if p["employee_id"] == e2["id"])
    all_months = admin.get(BASE + "/monthly").json()["data"]["items"]
    other_month = next(m for m in all_months if m["employee_id"] == e2["id"])
    uploaded = admin.post(
        BASE + f"/monthly/{other_month['id']}/evidence",
        params={
            "title": "Other evidence",
            "filename": "proof.txt",
            "evidence_date": str(date.today()),
        },
        content=b"Private other employee evidence",
    )
    assert uploaded.status_code == 201, uploaded.text
    other_evidence = uploaded.json()["data"]["id"]
    employee_login(admin, e1)
    assert admin.get("/api/v1/employees").status_code == 403
    for path in [
        "roles",
        "units",
        "directory",
        "mappings",
        "role-assignments",
        "projects",
        "project-assignments",
    ]:
        assert admin.get(BASE + "/" + path).status_code == 403
    own_plans = admin.get(BASE + "/plans").json()["data"]["items"]
    assert [p["id"] for p in own_plans] == [own["id"]]
    assert admin.get(BASE + "/plans/" + other["id"]).status_code == 404
    assert (
        admin.get(BASE + "/plans", params={"employee_id": e2["id"]}).json()["data"][
            "total"
        ]
        == 0
    )
    assert (
        admin.get(BASE + "/evidence/" + other_evidence + "/download").status_code == 404
    )
    assert (
        admin.post(
            BASE + "/targets",
            json={
                "plan_id": own["id"],
                "period_id": period["id"],
                "value": "999",
                "reason": "tampering",
            },
        ).status_code
        == 403
    )
    assert (
        admin.post(
            BASE + "/actuals",
            json={
                "plan_id": other["id"],
                "period_id": period["id"],
                "value": "999",
                "reason": "tampering",
            },
        ).status_code
        == 404
    )
    assert (
        admin.post(
            BASE + f"/monthly/{other_month['id']}/evidence",
            params={
                "title": "Invalid access",
                "filename": "test.txt",
                "evidence_date": str(date.today()),
            },
            content=b"bad",
        ).status_code
        == 404
    )
    row = admin.get(BASE + "/monthly").json()["data"]["items"][0]
    payload = {
        "plan_id": own["id"],
        "period_id": period["id"],
        "value": "8",
        "reason": "Monthly achievement",
        "version": row["version"],
    }
    actual = post(admin, BASE + "/actuals", payload)
    assert actual["actual"] == "8"
    assert admin.post(BASE + "/actuals", json=payload).status_code == 409
    upload = admin.post(
        BASE + f"/monthly/{row['id']}/evidence",
        params={
            "title": "Output sheet",
            "filename": "proof.txt",
            "evidence_date": str(date.today()),
        },
        content=b"Actual production evidence",
    )
    assert upload.status_code == 201, upload.text
    file_id = upload.json()["data"]["id"]
    assert (
        admin.get(BASE + f"/evidence/{file_id}/download").content
        == b"Actual production evidence"
    )
    assert admin.get(BASE + "/history").json()["data"]["total"] == 4
    assert (
        admin.get(BASE + "/history", params={"plan_id": other["id"]}).json()["data"][
            "total"
        ]
        == 0
    )
    assert b"P002" not in admin.get(BASE + "/export/monthly").content
    annual = admin.get(BASE + "/annual").json()["data"]["items"][0]
    assert (
        annual["annual_target"] == "10"
        and annual["annual_actual"] == "8"
        and annual["evidence_count"] == 1
    )
    assert admin.get(BASE + "/dashboard").json()["data"]["plans"] == 1


def test_mapping_backfill_snapshot_and_duplicate_assignment(admin):
    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    assignment = admin.get(BASE + "/role-assignments").json()["data"]["items"][0]
    data = {
        "employee_id": assignment["employee_id"],
        "role_id": role["id"],
        "effective_from": assignment["effective_from"],
        "reason": "duplicate role",
    }
    assert admin.post(BASE + "/role-assignments", json=data).status_code == 409
    edited = admin.put(
        BASE + "/directory/" + kpa["id"],
        json={
            "code": "KPA01",
            "name": "Renamed output",
            "unit_id": kpa["unit_id"],
            "version": kpa["version"],
        },
    )
    assert edited.status_code == 200, edited.text
    assert all(
        p["kpa_name"] == "Renamed output"
        for p in admin.get(BASE + "/plans").json()["data"]["items"]
    )
    new = post(
        admin,
        BASE + "/directory",
        {"code": "KPA02", "name": "Quality output", "unit_id": kpa["unit_id"]},
    )
    post(admin, BASE + "/mappings", {"role_id": role["id"], "kpa_id": new["id"]})
    assert admin.get(BASE + "/plans").json()["data"]["total"] == 4
    assert (
        admin.put(
            BASE + "/mappings/" + mapping["id"],
            json={
                "role_id": role["id"],
                "kpa_id": kpa["id"],
                "is_active": False,
                "version": mapping["version"],
            },
        ).status_code
        == 200
    )
    assert admin.get(BASE + "/plans").json()["data"]["total"] == 4


def test_target_import_preview_binding_and_atomic_validation(admin):
    _, _, _, _, _, plans, period = fixture_flow(admin)
    content = f"Plan ID,Period ID,Target\n{plans[0]['id']},{period['id']},15\n{plans[1]['id']},{period['id']},20\n".encode()
    response = admin.post(
        BASE + "/targets/import/preview?filename=targets.csv", content=content
    )
    assert response.status_code == 200, response.text
    preview = response.json()["data"]
    assert not preview["errors"]
    altered = [dict(r) for r in preview["rows"]]
    altered[0]["value"] = "900"
    assert (
        admin.post(
            BASE + "/targets/import/confirm",
            json={"rows": altered, "token": preview["token"]},
        ).status_code
        == 409
    )
    assert all(
        m["target"] == "10"
        for m in admin.get(BASE + "/monthly").json()["data"]["items"]
    )
    assert (
        post(
            admin,
            BASE + "/targets/import/confirm",
            {"rows": preview["rows"], "token": preview["token"]},
        )["imported"]
        == 2
    )
    assert (
        admin.post(
            BASE + "/targets/import/confirm",
            json={"rows": preview["rows"], "token": preview["token"]},
        ).status_code
        == 409
    )
    invalid = content + b"foreign-plan,foreign-period,10\n"
    preview = admin.post(
        BASE + "/targets/import/preview?filename=targets.csv", content=invalid
    ).json()["data"]
    assert preview["errors"] and preview["token"] is None


def test_cross_org_and_invalid_values(admin, db):
    _, _, role, kpa, _, plans, period = fixture_flow(admin)
    foreign = Organization(code="FOREIGN", name="Foreign Organization")
    db.add(foreign)
    db.flush()
    foreign_role = BusinessRole(
        organization_id=foreign.id, code="OTHER", name="Other role"
    )
    db.add(foreign_role)
    db.commit()
    assert (
        admin.post(
            BASE + "/mappings", json={"role_id": foreign_role.id, "kpa_id": kpa["id"]}
        ).status_code
        == 404
    )
    row = admin.get(BASE + "/monthly").json()["data"]["items"][0]
    for value in ["NaN", "Infinity", "not a number"]:
        assert (
            admin.post(
                BASE + "/actuals",
                json={
                    "plan_id": row["plan_id"],
                    "period_id": period["id"],
                    "value": value,
                    "reason": "Invalid data",
                    "version": row["version"],
                },
            ).status_code
            == 422
        )
    assert (
        admin.post(
            BASE + f"/monthly/{row['id']}/evidence",
            params={
                "title": "Invalid PDF",
                "filename": "test.pdf",
                "evidence_date": str(date.today()),
            },
            content=b"<script>not pdf</script>",
        ).status_code
        == 422
    )


def test_directory_import_and_report_formats(admin):
    content = b"KPA Code,KPA Name,Description,UOM Code,Evidence Required\nNEW_KPA,New output,Production,NOS,true\n"
    response = admin.post(
        BASE + "/directory/import/preview?filename=kpas.csv", content=content
    )
    assert response.status_code == 200, response.text
    preview = response.json()["data"]
    assert preview["token"] and not preview["errors"]
    assert admin.get(BASE + "/directory").json()["data"]["total"] == 0
    response = admin.post(
        BASE + "/directory/import/confirm?filename=kpas.csv",
        content=content,
        headers={"X-Import-Preview": preview["token"]},
    )
    assert response.status_code == 200, response.text
    assert admin.get(BASE + "/directory").json()["data"]["total"] == 1
    assert (
        admin.post(
            BASE + "/directory/import/confirm?filename=kpas.csv",
            content=content,
            headers={"X-Import-Preview": preview["token"]},
        ).status_code
        == 409
    )
    for format, signature in [
        ("pdf", b"%PDF"),
        ("xlsx", b"PK"),
        ("csv", b"\xef\xbb\xbf"),
    ]:
        response = admin.get(BASE + "/export/directory?format=" + format)
        assert response.status_code == 200, (
            response.text[:200] if format == "csv" else response.status_code
        )
        assert response.content.startswith(signature)
