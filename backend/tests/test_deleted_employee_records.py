import calendar
from datetime import date
from test_foundation import employee
from test_performance import post, BASE

FLOW = BASE + "/workflow"


def test_deleted_employee_leaves_dashboard_and_review_queue(admin):
    """Deleting an employee kept their submitted months in the admin dashboard and the
    Review & Approval queue, with no way to act on them."""
    day = date.today()
    start, end = day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])
    role = post(admin, FLOW + "/security/roles", {"name": "Deleted Check Role"})
    post(admin, BASE + "/library", {"DARPAN_DEPT_CODE": "PRJ", "DARPAN_DEPT_NAME": "Projects", "KPA_CODE": "DEL01",
                                    "KPA_NAME": "Deleted check KPA", "KPA_UNIT": "NOS", "Role": "Deleted Check Role",
                                    "evidence_required": False})
    person = post(admin, "/api/v1/employees", employee("DEL001"))
    post(admin, "/api/v1/accounts", {"employee_id": person["id"], "role_id": role["id"], "scope": "self"})
    cycle = post(admin, "/api/v1/appraisal-cycles", {"name": "Deleted check year", "start_date": str(start), "end_date": str(end)})
    period = next(c for c in admin.get(BASE + "/cycles").json()["data"] if c["id"] == cycle["id"])["periods"][0]
    plan = next(p for p in admin.get(BASE + "/plans").json()["data"]["items"] if p["employee_id"] == person["id"])
    post(admin, BASE + "/targets", {"plan_id": plan["id"], "period_id": period["id"], "value": "10", "reason": "Monthly plan"})
    opened = admin.put("/api/v1/appraisal-cycles/" + cycle["id"], json={
        "name": cycle["name"], "start_date": str(start), "end_date": str(end), "status": "Open", "version": cycle["version"]})
    assert opened.status_code == 200, opened.text
    row = next(r for r in admin.get(FLOW + "/monthly", params={"cycle_id": cycle["id"]}).json()["data"]["items"] if r["plan_id"] == plan["id"])
    saved = post(admin, BASE + "/actuals", {"plan_id": plan["id"], "period_id": period["id"], "value": "9", "reason": "Actual", "version": row["version"]})
    post(admin, FLOW + f"/monthly/{row['id']}/action", {"action": "submit", "version": saved["version"]})

    queue = lambda: [r["id"] for r in admin.get(FLOW + "/monthly", params={"mode": "reviews"}).json()["data"]["items"]]
    board = lambda: admin.get(FLOW + "/admin/dashboard", params={"cycle_id": cycle["id"]}).json()["data"]
    assert row["id"] in queue() and board()["submitted"] == 1

    current = admin.get("/api/v1/employees/" + person["id"]).json()["data"]
    deleted = admin.request("DELETE", "/api/v1/employees/" + person["id"], json={"version": current["version"], "reason": "Left the department"})
    assert deleted.status_code == 200, deleted.text
    assert row["id"] not in queue()
    after = board()
    assert after["submitted"] == 0 and after["achievement"] is None
