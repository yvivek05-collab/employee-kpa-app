from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.models import User
from app.services.owner import ensure_owner, OWNER_LOGIN

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
OWNER_DEFAULT = "Vaav@06182410"  # the owner's default password (only its hash is in the app)
PASSWORD = "Owner!Passw0rd#1"


def sign_in(identifier, password):
    client = TestClient(app, headers={"Origin": "http://localhost:5173"})
    r = client.post("/api/v1/auth/login", json={"identifier": identifier, "password": password})
    assert r.status_code == 200, r.text
    client.headers["Authorization"] = "Bearer " + r.json()["data"]["access_token"]
    return client


def test_builtin_owner_and_branding_only_for_super_admin(admin, db):
    # The owner exists on every installation, independent of the admins.
    owner_row = db.scalar(select(User).where(User.email == OWNER_LOGIN))
    assert owner_row and owner_row.is_super_admin and not owner_row.employee_id
    assert ensure_owner(db) == "kept"  # installs never recreate or reset it

    public = TestClient(app).get("/api/v1/branding").json()["data"]
    assert public["short_name"] == "SAIL RSP" and public["logo_url"] is None

    # Administrators cannot see or create Super Admins, and do not see the owner.
    # Company Admins may brand their own company (Phase 5); Super Admin accounts stay out of reach.
    assert admin.put("/api/v1/branding", json={"organization_name": "XCo", "short_name": "XY", "application_name": "App"}).status_code == 200
    assert admin.get("/api/v1/super-admins").status_code == 403
    assert admin.post("/api/v1/super-admins", json={"login": "Second", "full_name": "Second", "password": PASSWORD}).status_code == 403
    listed = admin.get("/api/v1/performance/workflow/security").json()["data"]["accounts"]
    assert OWNER_LOGIN not in {a["email"] for a in listed}
    assert admin.post(f"/api/v1/performance/workflow/security/accounts/{owner_row.id}/reset-password", json={"password": "Another!Pass123"}).status_code == 403

    owner = sign_in("Ayansh", OWNER_DEFAULT)  # login name is case-insensitive
    me = owner.get("/api/v1/auth/me").json()["data"]
    assert me["super_admin"] is True and "branding.manage" in me["permissions"] and "admin.users" in me["permissions"]
    assert me["must_change_password"] is False
    # Super Admin can do anything an administrator can.
    assert owner.get("/api/v1/audit-logs").status_code == 200
    assert owner.get("/api/v1/performance/workflow/security").status_code == 200

    branded = owner.put("/api/v1/branding", json={"organization_name": "Bhilai Steel Plant", "short_name": "SAIL BSP", "application_name": "KPA Portal"})
    assert branded.status_code == 200, branded.text
    assert owner.put("/api/v1/branding/logo", content=b"<svg/>").status_code == 415
    assert owner.put("/api/v1/branding/logo", content=PNG).status_code == 200
    public = TestClient(app).get("/api/v1/branding").json()["data"]
    assert public["short_name"] == "SAIL BSP" and public["organization_name"] == "Bhilai Steel Plant"
    assert TestClient(app).get(public["logo_url"]).content == PNG
    owner.delete("/api/v1/branding/logo")
    assert TestClient(app).get("/api/v1/branding").json()["data"]["logo_url"] is None

    # The owner can add and remove other Super Admins, but the owner itself cannot be removed.
    made = owner.post("/api/v1/super-admins", json={"login": "Deputy", "full_name": "Deputy Owner", "password": PASSWORD})
    assert made.status_code == 201, made.text
    deputy = sign_in("deputy", PASSWORD)
    assert deputy.delete(f"/api/v1/super-admins/{owner_row.id}").status_code == 409
    assert owner.delete(f"/api/v1/super-admins/{made.json()['data']['id']}").status_code == 200


def test_super_admin_login_id_change(admin, db):
    owner_row = db.scalar(select(User).where(User.is_owner.is_(True)))
    owner = sign_in("Ayansh", OWNER_DEFAULT)
    deputy_id = owner.post("/api/v1/super-admins", json={"login": "Deputy2", "full_name": "Deputy Two", "password": PASSWORD}).json()["data"]["id"]
    deputy = sign_in("deputy2", PASSWORD)

    # Administrators cannot; a deputy cannot rename the owner; wrong password refused.
    assert admin.put(f"/api/v1/super-admins/{deputy_id}/login", json={"login": "x123", "current_password": PASSWORD}).status_code == 403
    assert deputy.put(f"/api/v1/super-admins/{owner_row.id}/login", json={"login": "boss1", "current_password": PASSWORD}).status_code == 403
    assert owner.put(f"/api/v1/super-admins/{deputy_id}/login", json={"login": "dep3", "current_password": "wrong"}).status_code == 403
    assert owner.put(f"/api/v1/super-admins/{deputy_id}/login", json={"login": "Ayansh", "current_password": OWNER_DEFAULT}).status_code == 409

    # The owner renames the deputy: the deputy is signed out and uses the new ID.
    r = owner.put(f"/api/v1/super-admins/{deputy_id}/login", json={"login": "Dep.Three", "current_password": OWNER_DEFAULT})
    assert r.status_code == 200 and r.json()["data"]["login"] == "dep.three"
    assert deputy.get("/api/v1/auth/me").status_code == 401
    sign_in("dep.three", PASSWORD)

    # The owner renames itself; installs keep the renamed owner and do not recreate "ayansh".
    assert owner.put(f"/api/v1/super-admins/{owner_row.id}/login", json={"login": "PlatformOwner", "current_password": OWNER_DEFAULT}).status_code == 200
    assert ensure_owner(db) == "kept"
    assert db.scalar(select(User).where(User.email == OWNER_LOGIN)) is None
    sign_in("platformowner", OWNER_DEFAULT)
    listed = owner.get("/api/v1/super-admins").json()["data"]["accounts"]
    assert any(a["owner"] and a["login"] == "platformowner" for a in listed)


def test_audit_archive_hides_without_deleting(admin, db):
    from datetime import date, timedelta
    from app.models import AuditLog
    owner = sign_in("Ayansh", OWNER_DEFAULT)
    company_id = db.scalar(select(User.organization_id).where(User.is_owner.is_(True)))
    total = db.query(AuditLog).filter(AuditLog.organization_id == company_id).count()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert owner.post("/api/v1/platform/audit/archive", json={"company_id": company_id, "before": tomorrow}).status_code == 422
    assert admin.post("/api/v1/platform/audit/archive", json={"company_id": company_id, "before": date.today().isoformat()}).status_code == 403

    # Download, then hide entries before today.
    xlsx = owner.get("/api/v1/platform/audit/archive/download", params={"company_id": company_id, "before": date.today().isoformat()})
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    r = owner.post("/api/v1/platform/audit/archive", json={"company_id": company_id, "before": date.today().isoformat()})
    assert r.status_code == 200, r.text
    # Nothing deleted, chain still verifies, entries can be shown again.
    assert db.query(AuditLog).filter(AuditLog.organization_id == company_id).count() >= total
    assert all(v["ok"] for v in owner.post("/api/v1/platform/audit/verify", params={"company_id": company_id}).json()["data"])
    shown = owner.get("/api/v1/platform/audit", params={"company_id": company_id, "include_archived": True}).json()["data"]["total"]
    hidden = owner.get("/api/v1/platform/audit", params={"company_id": company_id}).json()["data"]["total"]
    assert shown >= hidden
    assert owner.post("/api/v1/platform/audit/archive", json={"company_id": company_id, "before": None}).status_code == 200
    assert owner.get("/api/v1/platform/audit", params={"company_id": company_id}).json()["data"]["total"] >= shown
