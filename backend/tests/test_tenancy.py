"""Multi-company foundation: platform Super Admin, company isolation, status,
subscription, user limits, module switches and Company Admin controls."""
from datetime import date, timedelta
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.models import User, Role, UserRole, Organization, Notification
from app.core.security import hash_password
from test_foundation import employee

PASSWORD = "TestPassword!123"
P = "/api/v1/platform/companies"


def login(client, identifier, password=PASSWORD, company=None):
    body = {"identifier": identifier, "password": password}
    if company:
        body["company"] = company
    return client.post("/api/v1/auth/login", json=body)


def as_user(identifier, password=PASSWORD, company=None):
    c = TestClient(app)
    c.headers["Origin"] = "http://localhost:5173"
    r = login(c, identifier, password, company)
    assert r.status_code == 200, r.text
    c.headers["Authorization"] = "Bearer " + r.json()["data"]["access_token"]
    return c


@pytest.fixture
def platform(admin, db):
    """A platform Super Admin, a second company B and B's Company Admin."""
    home = db.scalar(select(Organization).where(Organization.code == "DEMO"))
    db.add(User(email="owner@example.org", full_name="Owner", organization_id=home.id, is_super_admin=True,
                password_hash=hash_password(PASSWORD)))
    db.commit()
    owner = as_user("owner@example.org")
    assert admin.get(P).status_code == 403  # a Company Admin is not the platform Super Admin
    b = owner.post(P, json={"code": "beta", "name": "Beta Steel", "plan": "Standard"})
    assert b.status_code == 201, b.text
    b = b.json()["data"]
    assert b["code"] == "BETA" and all(b["modules"].values()) and all(v for k, v in b["admin_permissions"].items() if k != "backup_deleted")
    assert b["admin_permissions"]["backup_deleted"] is False  # off until the Super Admin allows it
    role = db.scalar(select(Role).where(Role.name == "System Administrator"))
    badmin = User(email="admin@beta.example", full_name="Beta Admin", organization_id=b["id"], password_hash=hash_password(PASSWORD))
    db.add(badmin); db.flush()
    db.add(UserRole(user_id=badmin.id, role_id=role.id, scope="organization")); db.commit()
    return owner, b, as_user("admin@beta.example")


def settings(owner, company_id, **changes):
    current = owner.get(P + "/" + company_id).json()["data"]
    r = owner.put(P + "/" + company_id, json={"version": current["version"], **changes})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_companies_never_see_each_other(admin, platform):
    owner, b, beta = platform
    a_emp = admin.post("/api/v1/employees", json=employee("SAME01", full_name="Alpha Person")).json()["data"]
    b_emp = beta.post("/api/v1/employees", json=employee("SAME01", full_name="Beta Person", email="beta.person@example.org")).json()["data"]
    assert [e["id"] for e in beta.get("/api/v1/employees").json()["data"]["items"]] == [b_emp["id"]]
    assert a_emp["id"] not in [e["id"] for e in beta.get("/api/v1/employees", params={"page_size": 100}).json()["data"]["items"]]
    assert beta.get("/api/v1/employees/" + a_emp["id"]).status_code == 404
    assert beta.put("/api/v1/employees/" + a_emp["id"], json={"employee_number": "X", "version": 1}).status_code == 404
    assert beta.get("/api/v1/performance/project-contracts").json()["data"] == []
    assert beta.get("/api/v1/performance/structures").json()["data"] == []
    # The same Personal Number in two companies needs the Company Code to sign in.
    c = TestClient(app); c.headers["Origin"] = "http://localhost:5173"
    assert login(c, "SAME01", "SAME01").status_code == 409
    assert login(c, "SAME01", "SAME01", company="beta").status_code == 200
    assert login(c, "SAME01", "SAME01", company="DEMO").status_code == 200


def test_modules_and_admin_controls_are_enforced(admin, platform):
    owner, b, beta = platform
    settings(owner, b["id"], modules={"pms": False, "reports": False}, admin_permissions={"onboarding": False})
    me = beta.get("/api/v1/auth/me").json()["data"]["company"]
    assert me["modules"]["pms"] is False and me["modules"]["kpa"] is True and me["admin_permissions"]["onboarding"] is False
    refused = beta.get("/api/v1/performance/project-contracts")
    assert refused.status_code == 403 and "not enabled" in refused.json()["message"]
    assert beta.get("/api/v1/performance/workflow/reports/export").status_code == 403
    assert beta.get("/api/v1/employees").status_code == 200       # viewing stays allowed
    assert beta.post("/api/v1/employees", json=employee("B100", email="b100@example.org")).status_code == 403
    # Company A is unaffected, and the Super Admin is never restricted.
    assert admin.get("/api/v1/performance/project-contracts").status_code == 200
    assert admin.post("/api/v1/employees", json=employee("A100")).status_code == 201
    assert owner.get("/api/v1/auth/me").json()["data"]["company"]["modules"]["pms"] is True
    # Unknown switch names are refused.
    current = owner.get(P + "/" + b["id"]).json()["data"]
    assert owner.put(P + "/" + b["id"], json={"version": current["version"], "modules": {"chess": True}}).status_code == 422


def test_user_limit_blocks_new_employees_and_notifies(admin, db, platform):
    owner, b, beta = platform
    assert beta.post("/api/v1/employees", json=employee("B1", email="b1@example.org")).status_code == 201
    data = settings(owner, b["id"], user_limit=1)
    assert data["active_users"] == 1 and data["user_limit"] == 1
    refused = beta.post("/api/v1/employees", json=employee("B2", email="b2@example.org"))
    assert refused.status_code == 409 and "User limit reached" in refused.json()["message"]
    assert beta.get("/api/v1/employees").json()["data"]["total"] == 1
    kinds = [n["kind"] for n in beta.get("/api/v1/notifications").json()["data"]]
    assert "user_limit_reached" in kinds
    assert "user_limit_reached" in [n["kind"] for n in owner.get("/api/v1/platform/notifications").json()["data"]]
    settings(owner, b["id"], user_limit=2)
    assert beta.post("/api/v1/employees", json=employee("B2", email="b2@example.org")).status_code == 201


def test_status_and_subscription_control_sign_in(admin, platform):
    owner, b, beta = platform
    status = lambda action: owner.post(P + "/" + b["id"] + "/status", json={"action": action, "reason": "Contract review"})
    assert status("reactivate").status_code == 409            # not suspended
    assert status("suspend").json()["data"]["status"] == "Suspended"
    c = TestClient(app); c.headers["Origin"] = "http://localhost:5173"
    blocked = login(c, "admin@beta.example")
    assert blocked.status_code == 403 and "suspended" in blocked.json()["message"]
    assert beta.get("/api/v1/employees").status_code in (401, 403)  # existing sessions end too
    assert owner.get(P).status_code == 200                      # Super Admin keeps working
    assert status("reactivate").json()["data"]["status"] == "Active"
    assert login(c, "admin@beta.example").status_code == 200

    today = date.today()
    data = settings(owner, b["id"], subscription_start=str(today - timedelta(days=60)), subscription_end=str(today - timedelta(days=2)), grace_days=5)
    assert data["subscription_state"] == "grace"
    assert as_user("admin@beta.example").get("/api/v1/auth/me").json()["data"]["company"]["subscription_state"] == "grace"
    settings(owner, b["id"], grace_days=1)
    expired = login(c, "admin@beta.example")
    assert expired.status_code == 403 and "expired" in expired.json()["message"]
    assert status("archive").json()["data"]["status"] == "Archived"
    assert status("activate").json()["data"]["status"] == "Active"
    actions = [r["action"] for r in admin.get("/api/v1/audit-logs", params={"page_size": 100}).json()["data"]["items"]]
    assert actions == [a for a in actions if not a.startswith("platform.")]  # B's audit stays in B


def test_super_admin_manages_company_admins(admin, platform, db):
    owner, b, beta = platform
    url = P + "/" + b["id"] + "/admins"
    assert beta.get(url).status_code == 403                       # only the Super Admin
    assert [a["login"] for a in owner.get(url).json()["data"]] == ["admin@beta.example"]
    weak = owner.post(url, json={"full_name": "Second Admin", "login": "beta.admin2", "password": "short"})
    assert weak.status_code == 422
    created = owner.post(url, json={"full_name": "Second Admin", "login": "Beta.Admin2", "password": "Initial!Pass2026"})
    assert created.status_code == 201, created.text
    assert owner.post(url, json={"full_name": "Dup", "login": "beta.admin2", "password": "Initial!Pass2026"}).status_code == 409
    second_id = created.json()["data"]["id"]
    # First sign-in must change the password; then the admin works inside Beta only.
    c = TestClient(app); c.headers["Origin"] = "http://localhost:5173"
    token = login(c, "beta.admin2", "Initial!Pass2026").json()["data"]["access_token"]
    auth = {"Authorization": "Bearer " + token}
    assert c.get("/api/v1/auth/me", headers=auth).json()["data"]["must_change_password"] is True
    c.post("/api/v1/auth/change-password", headers=auth, json={"current_password": "Initial!Pass2026", "password": "Own!Password2026"})
    second = as_user("beta.admin2", "Own!Password2026")
    assert second.get("/api/v1/employees").status_code == 200
    # Suspend, reactivate, reset password, remove access.
    status = owner.put(f"{url}/{second_id}/status", json={"active": False, "reason": "Left the company"})
    assert status.status_code == 200 and login(c, "beta.admin2", "Own!Password2026").status_code == 401
    owner.put(f"{url}/{second_id}/status", json={"active": True, "reason": "Rejoined"})
    assert owner.post(f"{url}/{second_id}/reset-password", json={"password": "Reset!Pass20266"}).status_code == 200
    reset = login(c, "beta.admin2", "Reset!Pass20266")
    assert reset.status_code == 200
    assert c.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + reset.json()["data"]["access_token"]}).json()["data"]["must_change_password"] is True
    assert owner.delete(f"{url}/{second_id}").status_code == 200
    assert login(c, "beta.admin2", "Reset!Pass20266").status_code == 401  # admin-only login deactivated
    assert [a["login"] for a in owner.get(url).json()["data"]] == ["admin@beta.example"]
    # A Super Admin account cannot be managed as a Company Admin, and another company's admin is not found.
    owner_id = db.scalar(select(User.id).where(User.email == "owner@example.org"))
    assert owner.delete(f"{url}/{owner_id}").status_code == 404
    home = owner.get(P).json()["data"]
    demo = next(c for c in home if c["code"] == "DEMO")
    assert owner.delete(f"{P}/{demo['id']}/admins/{second_id}").status_code == 404
    actions = {r["action"] for r in beta.get("/api/v1/audit-logs", params={"page_size": 100}).json()["data"]["items"]}
    assert {"platform.company_admin_created", "platform.company_admin_suspended", "platform.company_admin_password_reset", "platform.company_admin_removed"} <= actions
