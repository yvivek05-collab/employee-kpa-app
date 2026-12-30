"""Phase 5: per-company branding, approval mode, white-label footer, CAPTCHA and OTP."""
import base64
import smtplib
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.models import AuditLog
from test_tenancy import platform, P  # noqa: F401  (fixture)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
DATA_PNG = "data:image/png;base64," + base64.b64encode(PNG).decode()
FORM = {"organization_name": "Beta Steel Ltd", "short_name": "BETA", "application_name": "Beta Performance Portal"}


def public(code=None):
    return TestClient(app).get("/api/v1/branding", params={"company": code} if code else {}).json()["data"]


def settings(owner, company_id, **changes):
    current = owner.get(P + "/" + company_id).json()["data"]
    r = owner.put(P + "/" + company_id, json={"version": current["version"], **changes})
    assert r.status_code == 200, r.text


def test_company_branding_is_separate_and_white_label_follows_plan(admin, platform):
    owner, beta, beta_admin = platform
    saved = beta_admin.put("/api/v1/branding", json={**FORM, "primary_color": "#123456", "accent_color": "#ABCDEF",
                                                     "welcome_heading": "Welcome to Beta", "support_email": "help@beta.example",
                                                     "privacy_url": "https://beta.example/privacy", "logo": DATA_PNG, "login_image": DATA_PNG,
                                                     "powered_by_placement": "right"})
    assert saved.status_code == 200, saved.text and saved.json()["data"]["status"] == "applied"
    b = public("beta")
    assert b["organization_name"] == "Beta Steel Ltd" and b["primary_color"] == "#123456" and b["company_code"] == "BETA"
    assert TestClient(app).get(b["logo_url"]).content == PNG and TestClient(app).get(b["login_image_url"]).content == PNG
    assert public()["short_name"] == "SAIL RSP"  # the first company is unchanged
    # Standard plan: smaller Powered-by with the company's placement; cannot be hidden yet.
    assert b["powered_by"] == {"show": True, "text": "Powered by Sutradhar PM", "size": "small", "placement": "right"}
    refused = beta_admin.put("/api/v1/branding", json={**FORM, "hide_powered_by": True})
    assert refused.status_code == 422 and "Premium" in refused.json()["message"]
    settings(owner, beta["id"], plan="Basic")
    assert public("beta")["powered_by"]["size"] == "full"
    settings(owner, beta["id"], plan="Premium", white_label=True)
    assert beta_admin.put("/api/v1/branding", json={**FORM, "hide_powered_by": True}).status_code == 200
    assert public("beta")["powered_by"] == {"show": False}
    # Invalid values are refused.
    for bad in [{"primary_color": "blue"}, {"privacy_url": "javascript:alert(1)"}, {"support_email": "nope"}, {"logo": "data:image/png;base64,PHN2Zz4="}]:
        assert beta_admin.put("/api/v1/branding", json={**FORM, **bad}).status_code in (415, 422)
    assert TestClient(app).get("/api/v1/branding", params={"company": "nosuch"}).status_code == 404
    # The Super Admin can switch the Company Admin's branding control off.
    settings(owner, beta["id"], admin_permissions={"branding": False})
    assert beta_admin.put("/api/v1/branding", json=FORM).status_code == 403


def test_branding_approval_mode(admin, platform, db):
    owner, beta, beta_admin = platform
    settings(owner, beta["id"], branding_approval=True)
    sent = beta_admin.put("/api/v1/branding", json={**FORM, "welcome_heading": "Pending heading", "logo": DATA_PNG})
    assert sent.status_code == 200 and sent.json()["data"]["status"] == "pending"
    assert public("beta")["welcome_heading"] is None                          # not live yet
    assert "branding_request" in [n["kind"] for n in owner.get("/api/v1/platform/notifications").json()["data"]]
    queue = owner.get("/api/v1/platform/branding-requests").json()["data"]
    assert len(queue) == 1 and queue[0]["code"] == "BETA"
    assert owner.get(f"/api/v1/platform/branding-requests/{queue[0]['id']}/image/logo").content == PNG
    assert beta_admin.get("/api/v1/platform/branding-requests").status_code == 403
    no_reason = owner.post(f"/api/v1/platform/branding-requests/{queue[0]['id']}/decision", json={"approve": False})
    assert no_reason.status_code == 422
    assert owner.post(f"/api/v1/platform/branding-requests/{queue[0]['id']}/decision", json={"approve": True}).status_code == 200
    live = public("beta")
    assert live["welcome_heading"] == "Pending heading" and live["logo_url"]
    # A second request is rejected with a reason; nothing changes.
    beta_admin.put("/api/v1/branding", json={**FORM, "welcome_heading": "Rejected heading"})
    second = owner.get("/api/v1/platform/branding-requests").json()["data"][0]
    assert owner.post(f"/api/v1/platform/branding-requests/{second['id']}/decision", json={"approve": False, "remarks": "Use the approved logo colours"}).status_code == 200
    assert public("beta")["welcome_heading"] == "Pending heading"
    view = beta_admin.get("/api/v1/branding/settings").json()["data"]
    assert view["last_decision"]["status"] == "Rejected" and view["pending"] is None
    # The Super Admin edits directly without approval.
    direct = owner.put(f"/api/v1/platform/companies/{beta['id']}/branding", json={**FORM, "welcome_heading": "Set by owner"})
    assert direct.status_code == 200 and public("beta")["welcome_heading"] == "Set by owner"
    actions = set(db.scalars(select(AuditLog.action)))
    assert {"branding.submitted_for_approval", "branding.request_approved", "branding.request_rejected", "branding.updated"} <= actions


def test_supplied_captcha_is_verified_before_repeated_failures(client, monkeypatch):
    from app.services import captcha
    monkeypatch.setattr(captcha.secrets, "choice", lambda alphabet: "A")
    challenge = client.get("/api/v1/auth/captcha").json()["data"]
    payload = {"identifier": "admin@example.org", "password": "TestPassword!123",
               "captcha_token": challenge["token"], "captcha_answer": "XXXXX"}
    assert client.post("/api/v1/auth/login", json=payload).status_code == 400
    fresh = client.get("/api/v1/auth/captcha").json()["data"]
    response = client.post("/api/v1/auth/login", json={**payload, "captcha_token": fresh["token"], "captcha_answer": "aaaaa"})
    assert response.status_code == 200, response.text
    assert client.post("/api/v1/auth/login", json={**payload, "captcha_token": fresh["token"], "captcha_answer": "aaaaa"}).status_code == 400


def test_captcha_after_repeated_failures(client, admin):
    wrong = {"identifier": "admin@example.org", "password": "Wrong!Password1"}
    for _ in range(3):
        assert client.post("/api/v1/auth/login", json=wrong).status_code == 401
    assert client.post("/api/v1/auth/login", json=wrong).status_code == 428          # security check now required
    challenge = client.get("/api/v1/auth/captcha").json()["data"]
    assert challenge["image"].startswith("data:image/png;base64,") and challenge["token"]
    bad = client.post("/api/v1/auth/login", json={**wrong, "password": "TestPassword!123", "captcha_token": challenge["token"], "captcha_answer": "XXXXX"})
    assert bad.status_code in (400, 429)
    # A token can be used once only.
    again = client.post("/api/v1/auth/login", json={**wrong, "captcha_token": challenge["token"], "captcha_answer": "XXXXX"})
    assert again.status_code in (400, 429)


def test_captcha_answer_is_checked(client, admin, monkeypatch):
    from app.services import captcha
    monkeypatch.setattr(captcha.secrets, "choice", lambda alphabet: "A")       # answer becomes AAAAA
    wrong = {"identifier": "admin@example.org", "password": "Wrong!Password1"}
    for _ in range(3):
        client.post("/api/v1/auth/login", json=wrong)
    challenge = client.get("/api/v1/auth/captcha").json()["data"]
    ok = client.post("/api/v1/auth/login", json={"identifier": "admin@example.org", "password": "TestPassword!123",
                                                 "captcha_token": challenge["token"], "captcha_answer": "aaaaa"})
    assert ok.status_code == 200, ok.text


def test_otp_sign_in(client, admin, monkeypatch, db):
    assert public()["otp_available"] is False
    assert client.post("/api/v1/auth/otp/request", json={"identifier": "admin@example.org"}).status_code == 503
    sent = {}

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self, **kwargs): pass
        def login(self, *a): pass
        def send_message(self, message): sent["body"] = message.get_content()

    from app.core.config import settings as cfg
    monkeypatch.setattr(cfg(), "smtp_host", "mail.example.org")
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    assert public()["otp_available"] is True
    assert client.post("/api/v1/auth/otp/request", json={"identifier": "admin@example.org"}).status_code == 200
    code = next(word.strip(".") for word in sent["body"].split() if word.strip(".").isdigit() and len(word.strip(".")) == 6)
    assert client.post("/api/v1/auth/otp/verify", json={"identifier": "admin@example.org", "code": "000000" if code != "000000" else "111111"}).status_code == 401
    signed = client.post("/api/v1/auth/otp/verify", json={"identifier": "admin@example.org", "code": code})
    assert signed.status_code == 200, signed.text
    assert client.post("/api/v1/auth/otp/verify", json={"identifier": "admin@example.org", "code": code}).status_code == 401  # one use
    assert db.scalar(select(AuditLog).where(AuditLog.action == "auth.otp_requested"))
