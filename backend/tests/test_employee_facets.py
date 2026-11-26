from test_foundation import employee


def test_employee_facets_count_distinct_assigned_names_and_filter(admin):
    def node(kind, code, name, parent_id=None):
        response = admin.post(
            "/api/v1/organization-nodes",
            json={"kind": kind, "code": code, "name": name, "parent_id": parent_id},
        )
        assert response.status_code == 201, response.text
        return response.json()["data"]

    plant = node("plant", "MAIN", "Main Plant")
    department = node("department", "PLAN", "Planning", plant["id"])
    node("department", "UNUSED", "Unused", plant["id"])
    first = node("designation", "LEAD1", "Project Lead")
    second = node("designation", "LEAD2", "Project Lead")
    node("designation", "UNUSED", "Unused")

    for number, designation in (("F001", first), ("F002", second)):
        response = admin.post(
            "/api/v1/employees",
            json=employee(number, plant_id=plant["id"], department_id=department["id"], designation_id=designation["id"]),
        )
        assert response.status_code == 201, response.text

    facets = admin.get("/api/v1/employees/facets")
    assert facets.status_code == 200, facets.text
    assert facets.json()["data"] == {
        "departments": ["Planning"],
        "designations": ["Project Lead"],
    }
    filtered = admin.get("/api/v1/employees?designation_name=Project%20Lead")
    assert filtered.status_code == 200, filtered.text
    assert filtered.json()["data"]["total"] == 2
    assert admin.get("/api/v1/employees?designation_name=Unused").json()["data"]["total"] == 0
