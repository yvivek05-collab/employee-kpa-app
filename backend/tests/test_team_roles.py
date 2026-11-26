from test_performance import post
from test_foundation import employee

TEAM = "/api/v1/performance/workflow/team"


def test_reporting_officer_assigns_kpa_roles_to_direct_reportees_only(admin, db):
    from sqlalchemy import select
    from app.models import Role
    admin_token = admin.headers["Authorization"]
    officer = post(admin, "/api/v1/employees", employee("RO001"))
    reportee = post(admin, "/api/v1/employees", employee("TM001", reporting_officer_id=officer["id"]))
    outsider = post(admin, "/api/v1/employees", employee("TM002"))
    kpa_role = post(admin, "/api/v1/performance/workflow/security/roles", {"name": "Project Engineer"})
    roles = admin.get("/api/v1/roles").json()["data"]
    # No Reporting Officer role: RO001 reviews because TM001 reports to them.
    reviewer = next(r for r in roles if r["name"] == "Employee")
    # The Super Admin role is never listed (2026-11-20); the test still uses it as an admin-level role.
    assert not any(r["name"] in ("Super Admin", "System Administrator") for r in roles)
    admin_role = {"id": db.scalar(select(Role.id).where(Role.name == "Super Admin"))}
    post(admin, "/api/v1/accounts", {"employee_id": officer["id"], "password": "TestPassword!123", "role_id": reviewer["id"], "scope": "self"})
    token = post(admin, "/api/v1/auth/login", {"identifier": "RO001", "password": "TestPassword!123"})["access_token"]
    admin.headers["Authorization"] = "Bearer " + token

    team = admin.get(TEAM + "/roles").json()["data"]
    assert [e["employee_number"] for e in team["employees"]] == ["TM001"]
    assert [r["name"] for r in team["roles"]] == ["Project Engineer"]

    # Every employee already has a login (SAIL Personal Number), so none is created here.
    granted = post(admin, TEAM + "/" + reportee["id"] + "/roles", {"role_id": kpa_role["id"]})
    assert granted["account_created"] is False
    team = admin.get(TEAM + "/roles").json()["data"]
    assert team["employees"][0]["roles"] == [{"id": kpa_role["id"], "name": "Project Engineer"}]

    # Not a direct reportee, or not a KPA role: refused.
    assert admin.post(TEAM + "/" + outsider["id"] + "/roles", json={"role_id": kpa_role["id"]}).status_code == 404
    assert admin.post(TEAM + "/" + reportee["id"] + "/roles", json={"role_id": admin_role["id"]}).status_code == 422

    assert admin.delete(TEAM + "/" + reportee["id"] + "/roles/" + kpa_role["id"]).status_code == 200
    assert admin.get(TEAM + "/roles").json()["data"]["employees"][0]["roles"] == []

    # An account without reporting-officer scope cannot use the team screen.
    admin.headers["Authorization"] = admin_token
    assert admin.post(TEAM + "/" + reportee["id"] + "/roles", json={"role_id": kpa_role["id"]}).status_code == 403
