"""Evidence backup / export: ZIP layout, index, password, permissions, expiry, retention, audit."""
import io
import zipfile
from datetime import datetime, timedelta, timezone
import pyzipper
from fastapi.testclient import TestClient
from app.main import app
from app.models import BackupJob
from test_storage import employee_with_month
from test_tenancy import platform, P, settings  # noqa: F401  (fixture)

B = "/api/v1/backups"


def fetch(client, job_id):
    """Ask for a short-lived link, then download without the sign-in header (as a browser does)."""
    link = client.post(f"{B}/{job_id}/link")
    assert link.status_code == 200, link.text
    browser = TestClient(app)
    return browser.get(link.json()["data"]["url"])


def test_backup_zip_layout_permissions_and_lifecycle(admin, db, platform):
    owner, beta_company, beta = platform
    worker, upload = employee_with_month(admin)
    assert upload(2000, "site photo report.pdf").status_code == 201
    assert upload(3000, "measurement.pdf").status_code == 201

    options = admin.get(B + "/options").json()["data"]
    assert "ST001" in [e["number"] for e in options["employees"]]
    assert options["controls"]["backup_generate"] and not options["controls"]["backup_deleted"]
    assert worker.get(B + "/options").status_code == 403  # employees cannot

    # Employee-wise backup: Company/EmpID - Name/FY/KPA/Month/files + details, with the index.
    job = admin.post(B, json={"kind": "employee", "include_personal": True})
    assert job.status_code == 202, job.text
    job = job.json()["data"]
    assert job["status"] == "Ready" and job["done_files"] == 2 and job["failed_files"] == 0 and job["total_files"] == 2
    response = fetch(admin, job["id"])
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(response.content)).namelist()
    folder = [n for n in names if n.endswith("/site photo report.pdf")][0]
    company, person, year, kpa, month, _ = folder.split("/")
    assert person == "ST001 - Storage Person" and year == "Storage year" and kpa == "Storage check"
    assert f"{company}/{person}/{year}/{kpa}/{month}/Evidence Details.pdf" in names
    assert {f"{company}/Evidence Index.xlsx", f"{company}/Evidence Index.pdf"} <= set(names)
    from openpyxl import load_workbook
    sheet = load_workbook(io.BytesIO(zipfile.ZipFile(io.BytesIO(response.content)).read(f"{company}/Evidence Index.xlsx"))).active
    header = [c.value for c in sheet[1]]
    assert header[:3] == ["Employee ID", "Employee name", "KPA code"] and "Email" in header and sheet.max_row == 3

    # KPA-wise backup with a password: Company/FY/KPA/EmpID - Name/files, AES-encrypted.
    assert admin.post(B, json={"kind": "kpa", "password": "short"}).status_code == 422
    secret = admin.post(B, json={"kind": "kpa", "password": "Backup!Pass2026"}).json()["data"]
    assert secret["encrypted"] is True and secret["status"] == "Ready"
    with pyzipper.AESZipFile(io.BytesIO(fetch(admin, secret["id"]).content)) as archive:
        archive.setpassword(b"Backup!Pass2026")
        names = archive.namelist()
        assert any(n.endswith("/Storage year/Storage check/ST001 - Storage Person/measurement.pdf") for n in names)
        assert any(n.endswith("/KPA Evidence Register.xlsx") for n in names)
        pdf = [n for n in names if n.endswith("measurement.pdf")][0]
        assert archive.read(pdf).startswith(b"%PDF")
    # Status filter: nothing is approved yet.
    assert admin.post(B, json={"kind": "kpa", "filters": {"status": "approved"}}).json()["data"]["total_files"] == 0

    # Controls set by the Super Admin.
    refused = admin.post(B, json={"kind": "employee", "include_deleted": True})
    assert refused.status_code == 403 and "deleted" in refused.json()["message"]
    demo = next(c for c in owner.get(P).json()["data"] if c["code"] == "DEMO")
    assert owner.post(B, json={"kind": "employee"}).status_code == 422  # the Super Admin chooses a company
    assert owner.post(B, json={"kind": "employee", "company_id": demo["id"], "include_deleted": True}).json()["data"]["status"] == "Ready"
    settings(owner, demo["id"], backup_settings={"link_hours": 2, "retention_days": 3, "password_required": True})
    assert admin.post(B, json={"kind": "employee"}).status_code == 422  # password now required
    settings(owner, demo["id"], admin_permissions={"backup_download": False})
    assert admin.post(f"{B}/{job['id']}/link").status_code == 403
    settings(owner, demo["id"], admin_permissions={"backup_download": True, "backup_generate": False})
    assert admin.post(B, json={"kind": "employee", "password": "Backup!Pass2026"}).status_code == 403

    # Companies never see each other's backups.
    assert beta.get(B).json()["data"] == []
    assert beta.post(f"{B}/{job['id']}/link").status_code == 404
    assert beta.post(B, json={"kind": "employee", "company_id": demo["id"]}).status_code == 403
    assert len(owner.get(B, params={"company_id": demo["id"]}).json()["data"]) == 4

    # Links are short-lived tickets for one backup only.
    url = admin.post(f"{B}/{job['id']}/link").json()["data"]["url"]
    assert TestClient(app).get(url.replace(job["id"], secret["id"])).status_code == 401
    assert TestClient(app).get(f"{B}/{job['id']}/download", params={"ticket": "nonsense"}).status_code == 401

    # Expiry and retention.
    row = db.get(BackupJob, job["id"])
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    assert next(j for j in admin.get(B).json()["data"] if j["id"] == job["id"])["status"] == "Link expired"
    assert admin.post(f"{B}/{job['id']}/link").status_code == 410
    from app.services import backups
    path = backups.base_dir() / db.get(BackupJob, job["id"]).file_path
    assert path.exists()
    row = db.get(BackupJob, job["id"])
    row.delete_after = datetime.now(timezone.utc) - timedelta(minutes=1)
    db.commit()
    assert next(j for j in admin.get(B).json()["data"] if j["id"] == job["id"])["status"] == "Removed"
    assert not path.exists()

    # Deleting a backup removes its file at once.
    deleted = admin.delete(f"{B}/{secret['id']}")
    assert deleted.status_code == 200 and deleted.json()["data"]["status"] == "Deleted"
    assert admin.post(f"{B}/{secret['id']}/link").status_code == 410

    actions = [r["action"] for page in (1, 2) for r in admin.get("/api/v1/audit-logs", params={"page_size": 100, "page": page}).json()["data"]["items"]]
    for action in ("backup.requested", "backup.generated", "backup.downloaded", "backup.link_expired",
                   "backup.removed_after_retention", "backup.deleted"):
        assert action in actions, action
    assert "backup_ready" in [n["kind"] for n in admin.get("/api/v1/notifications").json()["data"]]
