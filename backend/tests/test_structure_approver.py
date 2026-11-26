from test_performance import post, BASE
from test_foundation import employee

STRUCTURES = BASE + "/structures"


def login_with_role(admin, number, role_name, scope):
    e = post(admin, "/api/v1/employees", employee(number))
    role = next(r for r in admin.get("/api/v1/roles").json()["data"] if r["name"] == role_name)
    post(admin, "/api/v1/accounts", {"employee_id": e["id"], "password": "TestPassword!123", "role_id": role["id"], "scope": scope})
    return post(admin, "/api/v1/auth/login", {"identifier": number, "password": "TestPassword!123"})["access_token"]


def act(client, key, action):
    revision = client.get(STRUCTURES + "/" + key).json()["data"]["structure"]["version"]
    return client.post(STRUCTURES + "/" + key + "/actions/" + action, json={"version": revision, "reason": "Approver test"})


def test_structure_approver_approves_and_admin_keeps_override(admin):
    admin_token = admin.headers["Authorization"]
    # Structure Approver is no longer a role: a Company Admin assigns an alternate approver.
    approver = "Bearer " + login_with_role(admin, "ED001", "Employee", "self")
    ed = next(e for e in admin.get("/api/v1/employees", params={"search": "ED001"}).json()["data"]["items"] if e["employee_number"] == "ED001")
    assert admin.post(BASE + "/people/structure-approvers", json={"employee_id": ed["id"], "reason": "ED Projects approves"}).status_code == 201
    roles = [r["name"] for r in admin.get("/api/v1/roles").json()["data"]]
    assert "Structure Approver" not in roles and "Reporting Officer" not in roles
    plain = "Bearer " + login_with_role(admin, "EMP001", "Employee", "self")

    first = post(admin, STRUCTURES, {"effective_from": "2026-04-01", "reason": "Office order structure"})["id"]
    assert act(admin, first, "submit").status_code == 200

    # The approver sees the pending version and can approve it, but cannot submit or publish.
    admin.headers["Authorization"] = approver
    assert first in [v["id"] for v in admin.get(STRUCTURES).json()["data"]]
    assert act(admin, first, "publish").status_code == 403
    assert act(admin, first, "approve").status_code == 200

    # An employee without the role sees no unpublished versions and cannot approve.
    admin.headers["Authorization"] = admin_token
    second = post(admin, STRUCTURES, {"effective_from": "2026-05-01", "reason": "Second structure"})["id"]
    assert act(admin, second, "submit").status_code == 200
    admin.headers["Authorization"] = plain
    assert second not in [v["id"] for v in admin.get(STRUCTURES).json()["data"]]
    assert admin.post(STRUCTURES + "/" + second + "/actions/approve", json={"version": 1, "reason": "Unauthorised approval attempt"}).status_code == 403

    # The approver can return a version to draft; the administrator overrides and approves it.
    admin.headers["Authorization"] = approver
    assert act(admin, second, "reject").status_code == 200
    admin.headers["Authorization"] = admin_token
    assert act(admin, second, "submit").status_code == 200
    assert act(admin, second, "approve").status_code == 200
    # Admin may publish (this empty test chart is refused for content, not permission).
    published = act(admin, first, "publish")
    assert published.status_code == 422 and "employee" in published.text
