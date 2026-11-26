import io
import hashlib
from datetime import date, timedelta
from openpyxl import load_workbook
from app.models import PerformanceEvidence, MonthlyPerformance, AuditLog
from sqlalchemy import select
from test_performance import fixture_flow, BASE

FLOW = BASE + "/workflow"


def add_evidence(db, monthly, name, content=b"%PDF-1.4\nproof"):
    row = PerformanceEvidence(
        organization_id=monthly.organization_id, employee_id=monthly.employee_id, monthly_id=monthly.id,
        title="Proof " + name, evidence_date=date.today(), file_name=name, media_type="application/pdf",
        size=len(content), sha256=hashlib.sha256(content).hexdigest(), content=content,
        stored_bytes=len(content))  # an older file kept in the database, as after the migration
    db.add(row)
    db.flush()
    return row


def test_audit_log_downloads_as_excel_and_records_the_export(admin, db):
    fixture_flow(admin)
    response = admin.get("/api/v1/audit-logs/export", params={"date_from": str(date.today() - timedelta(days=1)), "date_to": str(date.today())})
    assert response.status_code == 200, response.text
    assert "spreadsheetml" in response.headers["content-type"]
    sheet = load_workbook(io.BytesIO(response.content)).active
    assert sheet.cell(1, 2).value == "Action"
    assert sheet.max_row > 1
    assert db.scalar(select(AuditLog).where(AuditLog.action == "audit.exported"))
    # Filters narrow the rows; a backwards range is refused.
    only = load_workbook(io.BytesIO(admin.get("/api/v1/audit-logs/export", params={"action": "audit.exported"}).content)).active
    assert {only.cell(r, 2).value for r in range(2, only.max_row + 1)} <= {"audit.exported"}
    assert admin.get("/api/v1/audit-logs/export", params={"date_from": "2026-05-02", "date_to": "2026-05-01"}).status_code == 422


def test_admin_permanently_deletes_evidence_files(admin, db):
    fixture_flow(admin)
    monthly = db.scalars(select(MonthlyPerformance)).first()
    keep = add_evidence(db, monthly, "keep.pdf")
    gone = add_evidence(db, monthly, "gone.pdf")
    db.commit()

    listed = admin.get(FLOW + "/evidence-admin").json()["data"]
    assert {r["file_name"] for r in listed["items"]} == {"keep.pdf", "gone.pdf"}
    assert listed["bytes"] == keep.size + gone.size

    # Delete one chosen file.
    result = admin.post(FLOW + "/evidence-admin/delete", json={"ids": [gone.id]})
    assert result.status_code == 200, result.text
    assert result.json()["data"] == {"deleted": 1, "bytes_freed": gone.size}
    db.expire_all()
    assert db.get(PerformanceEvidence, gone.id).content == b""
    assert db.get(PerformanceEvidence, gone.id).review_status == "Deleted"
    assert db.get(PerformanceEvidence, keep.id).content
    assert [r["file_name"] for r in admin.get(FLOW + "/evidence-admin").json()["data"]["items"]] == ["keep.pdf"]
    shown = admin.get(FLOW + "/evidence-admin", params={"include_deleted": True}).json()["data"]["items"]
    assert {r["file_name"]: r["status"] for r in shown}["gone.pdf"] == "File deleted"
    # Its download now explains the deletion.
    assert admin.get(FLOW + f"/evidence/{gone.id}/download").status_code == 410
    assert db.scalar(select(AuditLog).where(AuditLog.action == "evidence.file_deleted", AuditLog.entity_id == gone.id))

    # A range delete needs both dates; then it removes everything uploaded in that range.
    assert admin.post(FLOW + "/evidence-admin/delete", json={"date_from": str(date.today())}).status_code == 422
    assert admin.post(FLOW + "/evidence-admin/delete", json={"ids": [gone.id]}).status_code == 404
    ranged = admin.post(FLOW + "/evidence-admin/delete", json={"date_from": str(date.today() - timedelta(days=1)), "date_to": str(date.today() + timedelta(days=1))})
    assert ranged.json()["data"]["deleted"] == 1
    assert admin.get(FLOW + "/evidence-admin").json()["data"]["items"] == []
