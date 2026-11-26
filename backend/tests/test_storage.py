"""Company storage: quota, upload block, 80/90/100 % alerts and the dashboards."""
import calendar
from datetime import date
from test_foundation import employee
from test_performance import post, BASE
from test_tenancy import platform, P, as_user  # noqa: F401  (fixture)

FLOW = BASE + "/workflow"
MB = 1024 * 1024


def employee_with_month(admin):
    """An employee with a KPA, a target and an open month, signed in with their own password."""
    day = date.today()
    start, end = day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])
    role = post(admin, FLOW + "/security/roles", {"name": "Storage Engineer"})
    post(admin, BASE + "/library", {"DARPAN_DEPT_CODE": "PRJ", "DARPAN_DEPT_NAME": "Projects", "KPA_CODE": "ST01",
                                    "KPA_NAME": "Storage check", "KPA_UNIT": "NOS", "Role": "Storage Engineer"})
    person = post(admin, "/api/v1/employees", employee("ST001", full_name="Storage Person"))
    post(admin, "/api/v1/accounts", {"employee_id": person["id"], "role_id": role["id"], "scope": "self", "password": "Storage!Pass2026"})
    cycle = post(admin, "/api/v1/appraisal-cycles", {"name": "Storage year", "start_date": str(start), "end_date": str(end)})
    period = next(c for c in admin.get(BASE + "/cycles").json()["data"] if c["id"] == cycle["id"])["periods"][0]
    plan = next(p for p in admin.get(BASE + "/plans").json()["data"]["items"] if p["employee_id"] == person["id"])
    post(admin, BASE + "/targets", {"plan_id": plan["id"], "period_id": period["id"], "value": "10", "reason": "Monthly plan"})
    assert admin.put("/api/v1/appraisal-cycles/" + cycle["id"], json={"name": cycle["name"], "start_date": str(start), "end_date": str(end), "status": "Open", "version": cycle["version"]}).status_code == 200
    worker = as_user("ST001", "Storage!Pass2026")
    row = worker.get(FLOW + "/my-monthly", params={"cycle_id": cycle["id"]}).json()["data"]["items"][0]
    upload = lambda size, name="proof.pdf": worker.post(BASE + f"/monthly/{row['id']}/evidence", content=b"%PDF-1.4\n" + b"0" * (size - 9),
                                                         params={"title": "Proof", "filename": name, "evidence_date": str(day)})
    return worker, upload


def storage_settings(owner, company_id, **body):
    current = owner.get(P + "/" + company_id).json()["data"]
    r = owner.put(P + "/" + company_id + "/storage", json={"version": current["version"], "reason": "Storage plan", **body})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_quota_alerts_block_and_dashboards(admin, platform):
    owner, beta, beta_admin = platform
    demo = next(c for c in owner.get(P).json()["data"] if c["code"] == "DEMO")
    worker, upload = employee_with_month(admin)
    storage_settings(owner, demo["id"], storage_quota_mb=1, alert_levels=[80, 90, 100])

    first = upload(int(0.85 * MB))
    assert first.status_code == 201, first.text
    kinds = [n["kind"] for n in admin.get("/api/v1/notifications").json()["data"]]
    assert "storage_80" in kinds and "storage_90" not in kinds
    assert "storage_80" in [n["kind"] for n in owner.get("/api/v1/platform/notifications").json()["data"]]

    full = upload(int(0.2 * MB))
    assert full.status_code == 409 and "storage is full" in full.json()["message"]
    assert "storage_100" in [n["kind"] for n in admin.get("/api/v1/notifications").json()["data"]]
    # Existing evidence stays downloadable when storage is full.
    assert worker.get(FLOW + f"/evidence/{first.json()['data']['id']}/download").status_code == 200

    # Company Admin dashboard: own company only, with breakdowns and large files.
    mine = admin.get("/api/v1/storage").json()["data"]
    assert mine["code"] == "DEMO" and mine["files"] == 1 and 80 <= mine["percent"] < 90
    assert mine["by_file_type"][0]["name"] == "PDF" and mine["by_employee"][0]["files"] == 1
    assert {m["name"] for m in mine["by_module"]} >= {"KPA evidence", "Appraisal evidence", "PMS documents"}
    assert beta_admin.get("/api/v1/storage").json()["data"]["files"] == 0      # Beta sees only Beta
    assert worker.get("/api/v1/storage").status_code == 403                    # employees cannot

    # Super Admin: consolidated view, raise the quota, block uploads, unblock.
    rows = {r["code"]: r for r in owner.get("/api/v1/platform/storage").json()["data"]}
    assert rows["DEMO"]["files"] == 1 and rows["DEMO"]["allocated_bytes"] == MB and rows["BETA"]["used_bytes"] == 0
    storage_settings(owner, demo["id"], storage_quota_mb=5, alert_levels=[80, 90, 100])
    assert upload(int(0.2 * MB), "second.pdf").status_code == 201
    storage_settings(owner, demo["id"], storage_quota_mb=5, blocked=True, alert_levels=[80, 90, 100])
    blocked = upload(1000, "third.pdf")
    assert blocked.status_code == 409 and "blocked" in blocked.json()["message"]
    storage_settings(owner, demo["id"], storage_quota_mb=5, blocked=False, alert_levels=[80, 90, 100])
    assert upload(1000, "third.pdf").status_code == 201

    # Company Admin sets its own alert levels; invalid levels refused; disabled control hides it.
    assert admin.put("/api/v1/storage/alerts", json={"alert_levels": [75, 95]}).json()["data"]["alert_levels"] == [75, 95]
    assert admin.put("/api/v1/storage/alerts", json={"alert_levels": [0]}).status_code == 422
    current = owner.get(P + "/" + demo["id"]).json()["data"]
    owner.put(P + "/" + demo["id"], json={"version": current["version"], "admin_permissions": {"storage": False}})
    assert admin.get("/api/v1/storage").status_code == 403
    actions = [r["action"] for r in admin.get("/api/v1/audit-logs", params={"page_size": 100}).json()["data"]["items"]]
    assert "platform.storage_changed" in actions and "storage.alert_levels_changed" in actions
