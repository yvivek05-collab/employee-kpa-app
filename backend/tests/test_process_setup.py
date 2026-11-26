from datetime import date
from sqlalchemy import select
from app.models import User, NodeVersion, OrganizationLevelType, StructureVersion
from test_performance import post, BASE
from test_foundation import employee

FLOW = BASE + "/workflow"


def open_year(admin):
    day = date.today()
    year = day.year if day.month >= 4 else day.year - 1
    start, end = date(year, 4, 1), date(year + 1, 3, 31)
    return start, post(admin, "/api/v1/appraisal-cycles", {"name": "FY", "start_date": str(start), "end_date": str(end)})


def test_role_kpas_cover_the_whole_financial_year(admin):
    """Roles assigned mid-year must still allow targets for April onwards."""
    start, cycle = open_year(admin)
    role = post(admin, FLOW + "/security/roles", {"name": "Site Engineer"})
    post(admin, BASE + "/library", {"DARPAN_DEPT_CODE": "PRJ", "DARPAN_DEPT_NAME": "Projects", "KPA_CODE": "FY01",
                                    "KPA_NAME": "Milestones completed", "KPA_UNIT": "NOS", "Role": "Site Engineer"})
    person = post(admin, "/api/v1/employees", employee("FY001"))
    post(admin, "/api/v1/accounts", {"employee_id": person["id"], "role_id": role["id"], "scope": "self"})
    plan = next(p for p in admin.get(BASE + "/plans").json()["data"]["items"] if p["employee_id"] == person["id"])
    assert plan["effective_from"] == str(start)
    april = next(c for c in admin.get(BASE + "/cycles").json()["data"] if c["id"] == cycle["id"])["periods"][0]
    post(admin, BASE + "/targets", {"plan_id": plan["id"], "period_id": april["id"], "value": "10", "reason": "April target"})


def test_hod_matched_by_department_name(admin, db, client):
    """Standard departments have generated codes; a structure node named after the department must work."""
    org = db.scalar(select(User).where(User.email == "admin@example.org")).organization_id
    plant = post(admin, "/api/v1/organization-nodes", {"kind": "plant", "code": "RSP", "name": "Rourkela Steel Plant"})
    post(admin, f"/api/v1/organization-nodes/{plant['id']}/standard-departments", {})
    projects = next(d for d in admin.get("/api/v1/organization-nodes", params={"kind": "department", "search": "PROJECTS", "page_size": 100}).json()["data"]["items"] if d["name"] == "PROJECTS")
    assert projects["code"].startswith("DEPT_")
    head = post(admin, "/api/v1/employees", {"employee_number": "HOD9", "full_name": "Head Person", "department_id": projects["id"], "status": "Active",
                                             "designation_id": post(admin, "/api/v1/organization-nodes", {"kind": "designation", "code": "GM", "name": "General Manager"})["id"]})
    role = next(r for r in admin.get(FLOW + "/security").json()["data"]["roles"] if r["name"] == "Department Head")
    post(admin, "/api/v1/accounts", {"employee_id": head["id"], "role_id": role["id"], "scope": "department", "password": "TestPassword!123"})
    level = OrganizationLevelType(organization_id=org, code="DEPT", name="Department", level_order=2)
    version = StructureVersion(organization_id=org, number=1, effective_from=date(2026, 1, 1), reason="Structure", status="Published")
    db.add_all([level, version])
    db.flush()
    db.add(NodeVersion(structure_id=version.id, code="PRJ", name=" Projects ", type_id=level.id, type_name="Department",
                       head_id=head["id"], effective_from=date(2026, 1, 1)))
    db.commit()
    result = post(client, "/api/v1/auth/login", {"identifier": "HOD9", "password": "TestPassword!123"})
    client.headers["Authorization"] = "Bearer " + result["access_token"]
    dashboard = client.get(FLOW + "/department-head/dashboard").json()["data"]
    assert dashboard["configured"] and dashboard["department"]["name"] == "PROJECTS"
    assert [f["name"] for f in dashboard["focus"]] == ["Head Person"]
