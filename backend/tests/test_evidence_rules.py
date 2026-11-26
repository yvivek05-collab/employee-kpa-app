"""Evidence rules: Super Admin permitted formats, Company Admin module / type rules,
per-KPA formats, content-type check, size, count, video length, malware scan, disk
storage, preview, versions, soft delete and retention."""
import calendar
import hashlib
from datetime import date
from sqlalchemy import select
from app.models import PerformanceEvidence, AuditLog, KpaDefinition
from app.services import evidence_files, evidence_rules
from test_foundation import employee
from test_performance import post, BASE
from test_tenancy import platform, P, as_user  # noqa: F401  (fixture)
from test_data_admin import add_evidence

FLOW = BASE + "/workflow"
MB = 1024 * 1024
PDF, PNG = b"%PDF-1.4\n", b"\x89PNG\r\n\x1a\n"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 20


def month_for_upload(admin):
    day = date.today()
    start, end = day.replace(day=1), day.replace(day=calendar.monthrange(day.year, day.month)[1])
    role = post(admin, FLOW + "/security/roles", {"name": "Evidence Engineer"})
    post(admin, BASE + "/library", {"DARPAN_DEPT_CODE": "PRJ", "DARPAN_DEPT_NAME": "Projects", "KPA_CODE": "EV01",
                                    "KPA_NAME": "Evidence check", "KPA_UNIT": "NOS", "Role": "Evidence Engineer"})
    person = post(admin, "/api/v1/employees", employee("EV001", full_name="Evidence Person"))
    post(admin, "/api/v1/accounts", {"employee_id": person["id"], "role_id": role["id"], "scope": "self", "password": "Evidence!Pass2026"})
    cycle = post(admin, "/api/v1/appraisal-cycles", {"name": "Evidence year", "start_date": str(start), "end_date": str(end)})
    period = next(c for c in admin.get(BASE + "/cycles").json()["data"] if c["id"] == cycle["id"])["periods"][0]
    plan = next(p for p in admin.get(BASE + "/plans").json()["data"]["items"] if p["employee_id"] == person["id"])
    post(admin, BASE + "/targets", {"plan_id": plan["id"], "period_id": period["id"], "value": "10", "reason": "Monthly plan"})
    admin.put("/api/v1/appraisal-cycles/" + cycle["id"], json={"name": cycle["name"], "start_date": str(start), "end_date": str(end), "status": "Open", "version": cycle["version"]})
    worker = as_user("EV001", "Evidence!Pass2026")
    row = worker.get(FLOW + "/my-monthly", params={"cycle_id": cycle["id"]}).json()["data"]["items"][0]

    def upload(name, content):
        return worker.post(BASE + f"/monthly/{row['id']}/evidence", content=content,
                           params={"title": "Proof", "filename": name, "evidence_date": str(day)})
    return worker, upload, plan, row


def company_rules(admin, rules, extensions=("pdf",)):
    r = admin.put(FLOW + "/policy", json={"max_mb": 10, "extensions": list(extensions), "rating_scale": [], "rules": rules})
    return r


def test_files_on_disk_preview_versions_and_content_check(admin, db):
    worker, upload, plan, row = month_for_upload(admin)
    first = upload("proof.pdf", PDF + b"x" * 100)
    assert first.status_code == 201, first.text
    evidence = db.get(PerformanceEvidence, first.json()["data"]["id"])
    assert evidence.storage_path and evidence.stored_bytes == 109 and not evidence.content
    assert evidence_files.file_path(evidence).read_bytes().startswith(PDF)
    assert evidence.scan_status == "not_scanned"                       # no scanner on this PC
    assert worker.get(FLOW + f"/evidence/{evidence.id}/download").content.startswith(PDF)
    assert worker.get(FLOW + f"/evidence/{evidence.id}/preview").status_code == 200
    assert {"evidence.downloaded", "evidence.previewed"} <= set(db.scalars(select(AuditLog.action)))
    # A file whose content is not what its extension claims is refused.
    fake = upload("fake.pdf", b"MZ\x90\x00 not a pdf")
    assert fake.status_code == 422 and "does not match" in fake.json()["message"]
    # Replacing keeps the old version; history lists both.
    replaced = worker.post(FLOW + f"/evidence/{evidence.id}/replace", content=PDF + b"v2", params={"filename": "proof-v2.pdf"})
    assert replaced.status_code == 201, replaced.text
    versions = worker.get(FLOW + f"/evidence/{replaced.json()['data']['id']}/versions").json()["data"]
    assert [v["version"] for v in versions] == [2, 1] and all(v["file_kept"] for v in versions)
    # Soft delete keeps the file and records who removed it.
    assert worker.delete(FLOW + f"/evidence/{replaced.json()['data']['id']}").status_code == 200
    removed = db.get(PerformanceEvidence, replaced.json()["data"]["id"])
    db.refresh(removed)
    assert removed.review_status == "Deleted" and removed.deleted_at and evidence_files.available(removed)


def test_super_admin_and_company_rules(admin, db, platform, monkeypatch):
    owner, beta, _ = platform
    worker, upload, plan, row = month_for_upload(admin)
    demo = next(c for c in owner.get(P).json()["data"] if c["code"] == "DEMO")
    # Super Admin permits only PDF, PNG and MP4 for this company.
    current = owner.get(P + "/" + demo["id"]).json()["data"]
    assert owner.put(P + "/" + demo["id"], json={"version": current["version"], "evidence_formats": ["pdf", "png", "mp4"]}).status_code == 200
    assert owner.put(P + "/" + demo["id"], json={"version": current["version"] + 1, "evidence_formats": ["exe"]}).status_code == 422
    refused = upload("photo.jpg", b"\xff\xd8\xff\xe0 jpeg")
    assert refused.status_code == 422 and refused.json()["message"] == evidence_rules.NOT_PERMITTED
    # The Company Admin cannot go beyond what the Super Admin permits.
    assert company_rules(admin, {"modules": {"kpa": {"extensions": ["pdf", "xlsx"]}}}).status_code == 422
    rules = {"modules": {"kpa": {"extensions": ["pdf", "png", "mp4"], "max_files": 2, "mandatory": "per_kpa"}},
             "max_mb": {"pdf": 1, "image": 5, "video": 50}, "max_video_seconds": 120, "retention_days": 30}
    saved = company_rules(admin, rules, ("pdf", "png", "mp4"))
    assert saved.status_code == 200, saved.text
    effective = admin.get(FLOW + "/policy").json()["data"]["effective"]
    assert effective["modules"]["kpa"]["max_files"] == 2 and effective["max_mb"]["pdf"] == 1
    # Size per file type.
    big = upload("big.pdf", PDF + b"0" * (2 * MB))
    assert big.status_code == 413 and "1 MB" in big.json()["message"]
    # Employee sees what is accepted for the KPA.
    accepted = worker.get(FLOW + "/evidence-rules", params={"plan_id": plan["id"]}).json()["data"]
    assert accepted["accepted"] == ["mp4", "pdf", "png"] and accepted["max_files"] == 2
    # Video: length read by ffprobe (simulated here) above the limit is refused.
    monkeypatch.setattr(evidence_files, "video_seconds", lambda path: 600)
    long = upload("site.mp4", MP4)
    assert long.status_code == 422 and "maximum allowed is 2 min" in long.json()["message"]
    monkeypatch.setattr(evidence_files, "video_seconds", lambda path: 90)
    clip = upload("site.mp4", MP4)
    assert clip.status_code == 201 and clip.json()["data"]["duration_seconds"] == 90
    # Malware scan: an infected file is refused, audited and not kept.
    monkeypatch.setattr(evidence_files, "scan", lambda path: "infected")
    infected = upload("bad.pdf", PDF + b"eicar")
    assert infected.status_code == 422 and "security" in infected.json()["message"]
    assert db.scalar(select(AuditLog).where(AuditLog.action == "evidence.malware_blocked"))
    monkeypatch.setattr(evidence_files, "scan", lambda path: "clean")
    assert upload("ok.pdf", PDF + b"ok").status_code == 201
    # Files per KPA / month.
    third = upload("third.pdf", PDF + b"3")
    assert third.status_code == 422 and "At most 2" in third.json()["message"]
    # Per-KPA accepted formats narrow the module rule.
    kpa = db.scalar(select(KpaDefinition).where(KpaDefinition.code == "EV01"))
    assert admin.patch(BASE + f"/library/{kpa.id}/evidence-formats", json={"extensions": ["xls"]}).status_code == 422
    assert admin.patch(BASE + f"/library/{kpa.id}/evidence-formats", json={"extensions": ["png"]}).status_code == 200
    assert worker.get(FLOW + "/evidence-rules", params={"plan_id": plan["id"]}).json()["data"]["accepted"] == ["png"]
    # Retention: files younger than 30 days cannot be permanently erased.
    ids = [e.id for e in db.scalars(select(PerformanceEvidence).where(PerformanceEvidence.stored_bytes > 0))]
    kept = admin.post(FLOW + "/evidence-admin/delete", json={"ids": ids[:1]})
    assert kept.status_code == 409 and "retention" in kept.json()["message"]


def test_moving_database_files_to_disk(admin, db):
    from test_performance import fixture_flow
    from app.models import MonthlyPerformance
    from app.tools.move_evidence import move
    fixture_flow(admin)
    monthly = db.scalars(select(MonthlyPerformance)).first()
    old = add_evidence(db, monthly, "old.pdf", PDF + b"older file")
    db.commit()
    assert move(db) == (1, 0)
    db.refresh(old)
    assert old.storage_path and evidence_files.read_bytes(old) == PDF + b"older file"
    assert hashlib.sha256(evidence_files.read_bytes(old)).hexdigest() == old.sha256
    assert admin.get(FLOW + f"/evidence/{old.id}/download").content == PDF + b"older file"
    assert move(db) == (0, 0)  # safe to run again
