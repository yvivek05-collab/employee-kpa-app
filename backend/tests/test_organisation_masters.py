from test_performance import post


def test_fresh_install_can_build_masters_and_add_an_employee(admin):
    """A new deployment has no plant, department or designation: the screens must be able to create them."""
    plant = post(admin, "/api/v1/organization-nodes", {"kind": "plant", "code": "RSP", "name": "Rourkela Steel Plant"})
    url = f"/api/v1/organization-nodes/{plant['id']}/standard-departments"
    first = post(admin, url, {})
    assert first["created"] == first["provided"] > 100
    assert post(admin, url, {})["created"] == 0  # repeating adds nothing
    departments = admin.get("/api/v1/organization-nodes", params={"kind": "department", "search": "PROJECTS", "page_size": 100}).json()["data"]["items"]
    projects = next(d for d in departments if d["name"] == "PROJECTS")
    assert projects["parent_id"] == plant["id"]
    designation = post(admin, "/api/v1/organization-nodes", {"kind": "designation", "code": "AGM", "name": "Asst. General Manager"})
    created = admin.post("/api/v1/employees", json={
        "employee_number": "MASTER01", "full_name": "Test Person",
        "department_id": projects["id"], "designation_id": designation["id"], "status": "Active",
    })
    assert created.status_code == 201, created.text
    listed = admin.get("/api/v1/employees", params={"search": "MASTER01"}).json()["data"]["items"][0]
    assert listed["department_name"] == "PROJECTS" and listed["designation_name"] == "Asst. General Manager"
    # A department is not a plant.
    assert admin.post(f"/api/v1/organization-nodes/{projects['id']}/standard-departments", json={}).status_code == 422
