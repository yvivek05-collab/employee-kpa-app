"""One pass through the whole process using the same endpoints as the screens:
role -> KPA Library -> assign to user -> first-login password change -> target ->
actual + evidence -> submit -> verify -> approve -> reports -> remove role."""
import calendar
from datetime import date
from test_foundation import employee
from test_performance import post, BASE

FLOW = BASE + "/workflow"
SECURITY = FLOW + "/security"


def sign_in(client, identifier, password):
    result = post(client, "/api/v1/auth/login", {"identifier": identifier, "password": password})
    client.headers["Authorization"] = "Bearer " + result["access_token"]


def test_role_to_report_process_flow(admin):
    admin_token = admin.headers["Authorization"]
    day = date.today()
    start, end = day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])

    # Admin: role, KPA with evidence required, employee, account.
    role = post(admin, SECURITY + "/roles", {"name": "Site Engineer"})
    post(admin, BASE + "/library", {
        "DARPAN_DEPT_CODE": "PRJ", "DARPAN_DEPT_NAME": "Projects", "KPA_CODE": "E2E01",
        "KPA_NAME": "Milestones completed", "KPA_UNIT": "NOS", "Role": "Site Engineer",
        "evidence_required": True,
    })
    person = post(admin, "/api/v1/employees", employee("E2E001"))
    account = post(admin, "/api/v1/accounts", {"employee_id": person["id"], "role_id": role["id"], "scope": "self"})

    # Admin: financial year, monthly target, open the year.
    cycle = post(admin, "/api/v1/appraisal-cycles", {"name": "E2E year", "start_date": str(start), "end_date": str(end)})
    period = next(c for c in admin.get(BASE + "/cycles").json()["data"] if c["id"] == cycle["id"])["periods"][0]
    plan = next(p for p in admin.get(BASE + "/plans").json()["data"]["items"] if p["employee_id"] == person["id"])
    assert plan["kpa_code"] == "E2E01" and plan["evidence_required"] is True
    post(admin, BASE + "/targets", {"plan_id": plan["id"], "period_id": period["id"], "value": "10", "reason": "Monthly plan"})
    sheet = admin.put(BASE + "/targets/sheet", json={"cycle_id": cycle["id"], "items": [
        {"kpa_id": plan["kpa_id"], "months": [0, 12] + [None] * 10, "annual": 12, "remarks": ""}]})
    assert sheet.status_code == 200, sheet.text
    opened = admin.put("/api/v1/appraisal-cycles/" + cycle["id"], json={
        "name": cycle["name"], "start_date": str(start), "end_date": str(end), "status": "Open", "version": cycle["version"]})
    assert opened.status_code == 200, opened.text

    # Employee: the default password only allows a password change.
    sign_in(admin, "E2E001", "E2E001")
    assert admin.get("/api/v1/auth/me").json()["data"]["must_change_password"] is True
    assert admin.get(FLOW + "/my-plans", params={"cycle_id": cycle["id"]}).status_code == 403
    assert admin.post("/api/v1/auth/change-password", json={"current_password": "E2E001", "password": "E2E001"}).status_code == 422
    changed = admin.post("/api/v1/auth/change-password", json={"current_password": "E2E001", "password": "OwnPassword!2026"})
    assert changed.status_code == 200, changed.text
    sign_in(admin, "E2E001", "OwnPassword!2026")
    assert admin.get("/api/v1/auth/me").json()["data"]["must_change_password"] is False

    # Employee: sees the assigned KPA and target, saves a draft, cannot submit without evidence.
    plans = admin.get(FLOW + "/my-plans", params={"cycle_id": cycle["id"]}).json()["data"]["items"]
    assert [p["kpa_code"] for p in plans] == ["E2E01"]
    assert plans[0]["sheet_months"][:2] == [0, 12] and float(plans[0]["sheet_annual"]) == 12
    mine = admin.get(BASE + "/targets/role/my", params={"cycle_id": cycle["id"]})
    assert mine.status_code == 200, mine.text
    assert [r["kpa_code"] for r in mine.json()["data"]["rows"]] == ["E2E01"]
    assert mine.json()["data"]["rows"][0]["sheet_months"][:2] == [0, 12]
    row = admin.get(FLOW + "/my-monthly", params={"cycle_id": cycle["id"]}).json()["data"]["items"][0]
    assert row["target"] == "10" and row["can_edit_actual"] is True
    entry = {"plan_id": plan["id"], "period_id": period["id"], "value": "9", "reason": "Monthly actual"}
    draft = post(admin, BASE + "/actuals", {**entry, "version": row["version"]})
    assert draft["workflow_status"] == "Draft"
    blocked = admin.post(FLOW + "/monthly/save", json={"rows": [{**entry, "version": draft["version"]}]})
    assert blocked.status_code == 422, blocked.text
    upload = admin.post(BASE + f"/monthly/{row['id']}/evidence", content=b"%PDF-1.4\nproof",
                        params={"title": "Proof", "filename": "proof.pdf", "evidence_date": str(day)})
    assert upload.status_code == 201, upload.text
    evidence = upload.json()["data"]
    row = admin.get(FLOW + "/my-monthly", params={"cycle_id": cycle["id"]}).json()["data"]["items"][0]
    assert row["evidence_count"] == 1
    saved = post(admin, FLOW + "/monthly/save", {"rows": [{**entry, "version": row["version"]}]})[0]
    assert saved["workflow_status"] == "Submitted"
    # The employee cannot approve their own record.
    action = FLOW + f"/monthly/{row['id']}/action"
    assert admin.post(action, json={"action": "approve", "version": saved["version"]}).status_code == 403
    assert admin.get(FLOW + f"/evidence/{evidence['id']}/preview").status_code == 200

    # Reviewer: sees it pending, must verify evidence before approving.
    admin.headers["Authorization"] = admin_token
    pending = admin.get(FLOW + "/monthly", params={"mode": "reviews"}).json()["data"]["items"]
    assert [r["id"] for r in pending] == [row["id"]]
    assert admin.post(action, json={"action": "approve", "version": saved["version"]}).status_code == 422
    post(admin, FLOW + f"/evidence/{evidence['id']}/verify", {"status": "Verified"})
    current = admin.get(FLOW + "/monthly", params={"mode": "reviews"}).json()["data"]["items"][0]
    approved = post(admin, action, {"action": "approve", "version": current["version"]})
    assert approved["workflow_status"] == "Approved" and approved["target_locked"] is True

    # Results reach the dashboard, reports and exports.
    board = admin.get(FLOW + "/admin/dashboard", params={"cycle_id": cycle["id"]}).json()["data"]
    assert board["submitted"] == 1 and board["statuses"]["At Risk"] == 1 and board["achievement"] == 90.0
    report = admin.get(FLOW + "/monthly", params={"mode": "reports", "cycle_id": cycle["id"]}).json()["data"]["items"]
    assert [(r["actual"], r["status"]) for r in report] == [("9", "Approved")]
    for url in (FLOW + "/reports/export?format=xlsx&cycle_id=" + cycle["id"],
                FLOW + f"/annual-matrix/export?cycle_id={cycle['id']}&employee_id={person['id']}"):
        export = admin.get(url)
        assert export.status_code == 200 and export.content[:2] == b"PK", url

    # Admin removes the role from this one user: access to the KPA assignment ends, history stays.
    removed = admin.delete(SECURITY + f"/accounts/{account['id']}/roles/{role['id']}")
    assert removed.status_code == 200, removed.text
    listed = next(a for a in admin.get(SECURITY).json()["data"]["accounts"] if a["id"] == account["id"])
    assert listed["grants"] == []
    assert admin.delete(SECURITY + f"/accounts/{account['id']}/roles/{role['id']}").status_code == 404
    ended = next(p for p in admin.get(BASE + "/plans").json()["data"]["items"] if p["id"] == plan["id"])
    assert ended["effective_to"] == str(day)
    assert len(admin.get(FLOW + "/monthly", params={"mode": "reports", "cycle_id": cycle["id"]}).json()["data"]["items"]) == 1


def test_admin_cannot_remove_own_only_admin_role(admin):
    state = admin.get(SECURITY).json()["data"]
    me = admin.get("/api/v1/auth/me").json()["data"]
    grant = next(a for a in state["accounts"] if a["id"] == me["id"])["grants"][0]
    assert admin.delete(SECURITY + f"/accounts/{me['id']}/roles/{grant['role_id']}").status_code == 409
