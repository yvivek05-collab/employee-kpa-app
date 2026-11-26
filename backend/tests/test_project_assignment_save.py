from datetime import date
from test_foundation import employee

BASE = "/api/v1/performance"
BATCH = BASE + "/workflow/project-assignments/batch"


def post(client, path, data):
    response = client.post(path, json=data)
    assert response.status_code in (200, 201), response.text
    return response.json()["data"]


def current(admin, emp):
    rows = admin.get(BASE + "/project-assignments", params={"employee_id": emp, "status": "Active"}).json()["data"]["items"]
    return sorted((r["project_name"], r["role_name"]) for r in rows)


def test_project_assignment_saves_single_project_with_user_roles(admin):
    # No built-in project roles: the list is empty until a role is made in Users & Roles.
    assert admin.get(BASE + "/project-masters/roles").json()["data"]["items"] == []
    post(admin, BASE + "/workflow/security/roles", {"name": "Site Engineer"})
    post(admin, BASE + "/workflow/security/roles", {"name": "Planning Engineer"})
    roles = {r["name"]: r["id"] for r in admin.get(BASE + "/project-masters/roles").json()["data"]["items"]}
    assert set(roles) == {"Site Engineer", "Planning Engineer"}

    status = next(s for s in admin.get(BASE + "/project-masters/statuses").json()["data"]["items"] if s["code"] == "ACTIVE")
    p1 = post(admin, BASE + "/projects", {"code": "A1", "name": "Alpha", "status_id": status["id"], "reason": "Test project"})
    p2 = post(admin, BASE + "/projects", {"code": "B1", "name": "Beta", "status_id": status["id"], "reason": "Test project"})
    emp = post(admin, "/api/v1/employees", employee("PA001"))["id"]
    day = str(date.today().replace(day=1))

    # One project on its own saves.
    post(admin, BATCH, {"employee_id": emp, "effective_from": day, "reason": "One project",
                        "projects": [{"project_id": p1["id"], "role_id": roles["Site Engineer"]}]})
    assert current(admin, emp) == [("Alpha", "Site Engineer")]
    # Saving it again unchanged is refused rather than duplicated.
    assert admin.post(BATCH, json={"employee_id": emp, "reason": "Same", "projects": [
        {"project_id": p1["id"], "role_id": roles["Site Engineer"]}]}).status_code == 422
    # Changing the role of that single project needs no date.
    post(admin, BATCH, {"employee_id": emp, "reason": "Role change",
                        "projects": [{"project_id": p1["id"], "role_id": roles["Planning Engineer"]}]})
    assert current(admin, emp) == [("Alpha", "Planning Engineer")]
    # Swap to another single project: Alpha is released, Beta added.
    post(admin, BATCH, {"employee_id": emp, "effective_from": str(date.today()), "reason": "Moved",
                        "projects": [{"project_id": p2["id"], "role_id": roles["Site Engineer"]}]})
    assert current(admin, emp) == [("Beta", "Site Engineer")]
    # A role that is not from Users & Roles is refused.
    assert admin.post(BATCH, json={"employee_id": emp, "effective_from": day, "reason": "Bad role", "projects": [
        {"project_id": p1["id"], "role_id": "made-up"}]}).status_code == 422
    # KPA roles cannot be created outside Users & Roles.
    assert admin.post(BASE + "/roles", json={"code": "ARB", "name": "Arbitrary"}).status_code == 422


def test_project_with_old_builtin_role_does_not_block_other_changes(admin, db):
    from app.models import ProjectRole, ProjectAssignment, Employee
    from sqlalchemy import select

    post(admin, BASE + "/workflow/security/roles", {"name": "Site Engineer"})
    role = admin.get(BASE + "/project-masters/roles").json()["data"]["items"][0]["id"]
    status = next(s for s in admin.get(BASE + "/project-masters/statuses").json()["data"]["items"] if s["code"] == "ACTIVE")
    p1 = post(admin, BASE + "/projects", {"code": "O1", "name": "Old", "status_id": status["id"], "reason": "Test project"})
    p2 = post(admin, BASE + "/projects", {"code": "N1", "name": "New", "status_id": status["id"], "reason": "Test project"})
    emp = post(admin, "/api/v1/employees", employee("PA002"))["id"]
    org = db.get(Employee, emp).organization_id
    # An assignment made before this change, with a built-in role that is now inactive.
    old = ProjectRole(organization_id=org, code="MEMBER", name="Team Member", is_active=False)
    db.add(old); db.flush()
    db.add(ProjectAssignment(organization_id=org, employee_id=emp, project_id=p1["id"], role_id=old.id,
                             effective_from=date.today().replace(day=1)))
    db.commit()
    post(admin, BATCH, {"employee_id": emp, "effective_from": str(date.today()), "reason": "Add one", "projects": [
        {"project_id": p1["id"], "role_id": old.id}, {"project_id": p2["id"], "role_id": role}]})
    assert current(admin, emp) == [("New", "Site Engineer"), ("Old", "Team Member")]
    # Choosing the old role for a new project is refused.
    assert admin.post(BATCH, json={"employee_id": emp, "reason": "Bad", "projects": [
        {"project_id": p1["id"], "role_id": old.id}, {"project_id": p2["id"], "role_id": old.id}]}).status_code == 422
