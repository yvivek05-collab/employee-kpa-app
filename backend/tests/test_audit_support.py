"""Phase 6: tamper-evident audit log and consented Super Admin support access."""
from fastapi.testclient import TestClient
from sqlalchemy import select, update, delete
from app.main import app
from app.models import AuditLog, SupportSession, User
from test_foundation import employee
from test_tenancy import platform, P  # noqa: F401  (fixture)


def test_audit_chain_detects_changes_and_deletions(admin, platform, db):
    owner, beta, beta_admin = platform
    for i in range(3):
        beta_admin.post("/api/v1/employees", json=employee(f"AUD{i}", email=f"aud{i}@example.org"))
    report = {r["company_id"]: r for r in owner.post("/api/v1/platform/audit/verify").json()["data"]}
    assert report[beta["id"]]["ok"] is True and report[beta["id"]]["checked"] >= 3
    assert beta_admin.get("/api/v1/audit-logs/integrity").json()["data"]["ok"] is True
    assert beta_admin.post("/api/v1/platform/audit/verify").status_code == 403
    # Every row carries a fingerprint and, once sealed, a chain position.
    rows = list(db.scalars(select(AuditLog).where(AuditLog.organization_id == beta["id"]).order_by(AuditLog.chain_seq)))
    assert all(r.row_hash and r.chain_seq for r in rows)
    # Someone edits an entry directly in the database: detected.
    original = rows[1].action
    db.execute(update(AuditLog).where(AuditLog.id == rows[1].id).values(action="employee.harmless"))
    db.commit()
    broken = beta_admin.get("/api/v1/audit-logs/integrity").json()["data"]
    assert broken["ok"] is False and "changed" in broken["problem"] and broken["at_seq"] == rows[1].chain_seq
    db.execute(update(AuditLog).where(AuditLog.id == rows[1].id).values(action=original))
    db.commit()
    restored = beta_admin.get("/api/v1/audit-logs/integrity").json()["data"]
    assert restored["ok"] is True, restored
    # Someone deletes an entry: detected as missing.
    db.execute(delete(AuditLog).where(AuditLog.id == rows[0].id))
    db.commit()
    missing = beta_admin.get("/api/v1/audit-logs/integrity").json()["data"]
    assert missing["ok"] is False and "missing" in missing["problem"]
    # The platform view lists entries of every company with actor names.
    listed = owner.get("/api/v1/platform/audit", params={"company_id": beta["id"], "action": "employee"}).json()["data"]
    assert listed["total"] >= 2 and listed["items"][0]["actor"] == "Beta Admin"


def test_support_access_needs_consent_and_is_logged(admin, platform, db):
    owner, beta, beta_admin = platform
    target = db.scalar(select(User).where(User.email == "admin@beta.example"))
    base = "/api/v1/platform/support-sessions"
    body = {"company_id": beta["id"], "target_user_id": target.id, "reason": "Help with the employee import errors", "consent_method": "company_admin"}
    owner_row = db.scalar(select(User).where(User.email == "owner@example.org"))
    assert owner.post(base, json={**body, "target_user_id": owner_row.id}).status_code == 422   # never a Super Admin
    req = owner.post(base, json=body)
    assert req.status_code == 201, req.text
    sid = req.json()["data"]["id"]
    assert req.json()["data"]["status"] == "Requested"
    assert owner.post(f"{base}/{sid}/start").status_code == 409                                  # no consent yet
    assert "support_request" in [n["kind"] for n in beta_admin.get("/api/v1/notifications").json()["data"]]
    assert admin.post(f"/api/v1/support-requests/{sid}/decision", json={"approve": True}).status_code == 404  # other company
    assert beta_admin.post(f"/api/v1/support-requests/{sid}/decision", json={"approve": True}).status_code == 200

    # The Super Admin enters the company account; the banner data is available.
    started = owner.post(f"{base}/{sid}/start")
    assert started.status_code == 200, started.text
    support = TestClient(app)
    support.headers.update({"Origin": "http://localhost:5173", "Authorization": "Bearer " + started.json()["data"]["access_token"]})
    me = support.get("/api/v1/auth/me").json()["data"]
    assert me["id"] == target.id and me["support"]["super_admin"] == "Owner" and me["support"]["reason"].startswith("Help")
    # Actions are tagged with the support session; the user's password cannot be changed.
    assert support.post("/api/v1/employees", json=employee("SUP1", email="sup1@example.org")).status_code == 201
    tagged = db.scalar(select(AuditLog).where(AuditLog.action == "employee.create", AuditLog.support_session_id == sid))
    assert tagged is not None
    assert support.post("/api/v1/auth/change-password", json={"current_password": "x", "password": "Another!Pass2026"}).status_code == 403
    # Ending the session logs the logout time; the token stops working.
    assert support.post("/api/v1/auth/support/end").status_code == 200
    assert support.get("/api/v1/auth/me").status_code == 401
    session = db.scalar(select(SupportSession).where(SupportSession.id == sid))
    db.refresh(session)
    assert session.status == "Ended" and session.started_at and session.ended_at
    actions = [a for a in db.scalars(select(AuditLog.action).where(AuditLog.organization_id == beta["id"]))]
    for expected in ["support.access_requested", "support.access_approved", "support.session_started", "support.session_ended"]:
        assert expected in actions
    listed = owner.get(base).json()["data"][0]
    assert listed["consent_by"] == "Beta Admin" and listed["status"] == "Ended"


def test_attested_consent_and_denial(admin, platform, db):
    owner, beta, beta_admin = platform
    target = db.scalar(select(User).where(User.email == "admin@beta.example"))
    base = "/api/v1/platform/support-sessions"
    body = {"company_id": beta["id"], "target_user_id": target.id, "reason": "Urgent fix requested by phone", "consent_method": "attested"}
    assert owner.post(base, json=body).status_code == 422                                   # confirmation required
    assert owner.post(base, json={**body, "confirm": True}).status_code == 422             # reference required
    attested = owner.post(base, json={**body, "confirm": True, "consent_reference": "Email from MD, 14-11-2026 10:42"})
    assert attested.status_code == 201 and attested.json()["data"]["status"] == "Approved"
    # A Company Admin can deny a request; a reason is required.
    asked = owner.post(base, json={**body, "consent_method": "company_admin"}).json()["data"]["id"]
    assert beta_admin.post(f"/api/v1/support-requests/{asked}/decision", json={"approve": False}).status_code == 422
    assert beta_admin.post(f"/api/v1/support-requests/{asked}/decision", json={"approve": False, "remarks": "Not needed now"}).status_code == 200
    assert owner.post(f"{base}/{asked}/start").status_code == 409
    assert {r["status"] for r in beta_admin.get("/api/v1/support-requests").json()["data"]} == {"Approved", "Denied"}
