from conftest import account_for
import io
from datetime import date
from sqlalchemy import select
from openpyxl import Workbook
from app.models import (
    Employee,
    User,
    Role,
    UserRole,
    MonthlyPerformance,
    KpaDefinition,
    KpaWorkbookImport,
    ProjectAssignment,
)
from app.core.security import hash_password
from test_performance import fixture_flow, post, employee_login, BASE

FLOW = BASE + "/workflow"


def login(client, identifier):
    result = post(
        client,
        "/api/v1/auth/login",
        {"identifier": identifier, "password": "TestPassword!123"},
    )
    client.headers["Authorization"] = "Bearer " + result["access_token"]


def test_submit_return_resubmit_approve_evidence_and_locks(admin, db):
    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    row = next(
        m
        for m in admin.get(BASE + "/monthly").json()["data"]["items"]
        if m["employee_id"] == e1["id"]
    )
    officer = db.get(Employee, e2["id"])
    db.get(Employee, e1["id"]).reporting_officer_id = officer.id
    # Review rights come from being e1's reporting officer, not from a role.
    security = db.scalar(select(Role).where(Role.name == "Employee"))
    u = account_for(db,
        organization_id=officer.organization_id,
        employee_id=officer.id,
        email="officer@example.org",
        full_name="Officer",
        password_hash=hash_password("TestPassword!123"),
    )
    db.add(u)
    db.flush()
    db.add(UserRole(user_id=u.id, role_id=security.id, scope="self"))
    db.commit()
    employee_login(admin, e1)
    draft = post(
        admin,
        BASE + "/actuals",
        {
            "plan_id": row["plan_id"],
            "period_id": period["id"],
            "value": "120",
            "reason": "Verified monthly achievement",
            "version": row["version"],
        },
    )
    endpoint = FLOW + f"/monthly/{row['id']}/action"
    assert (
        admin.post(
            endpoint, json={"action": "submit", "version": draft["version"]}
        ).status_code
        == 422
    )
    f = admin.post(
        BASE + f"/monthly/{row['id']}/evidence",
        params={
            "title": "Proof",
            "filename": "proof.pdf",
            "evidence_date": str(date.today()),
        },
        content=b"%PDF-1.4\nEvidence",
    )
    assert f.status_code == 201, f.text
    evidence = f.json()["data"]
    submitted = post(admin, endpoint, {"action": "submit", "version": draft["version"]})
    assert submitted["workflow_status"] == "Submitted"
    assert (
        admin.post(
            BASE + "/actuals",
            json={
                "plan_id": row["plan_id"],
                "period_id": period["id"],
                "value": "130",
                "reason": "Attempt late edit",
                "version": submitted["version"],
            },
        ).status_code
        == 409
    )
    assert (
        admin.post(
            endpoint, json={"action": "approve", "version": submitted["version"]}
        ).status_code
        == 403
    )
    login(admin, "officer@example.org")
    pending = admin.get(FLOW + "/monthly", params={"mode": "reviews"}).json()["data"][
        "items"
    ]
    assert [r["id"] for r in pending] == [row["id"]]
    assert (
        admin.post(
            endpoint, json={"action": "approve", "version": submitted["version"]}
        ).status_code
        == 422
    )
    returned = post(
        admin,
        endpoint,
        {
            "action": "return",
            "version": submitted["version"],
            "remarks": "Add calculation details",
        },
    )
    login(admin, e1["employee_number"])
    corrected = post(
        admin,
        BASE + "/actuals",
        {
            "plan_id": row["plan_id"],
            "period_id": period["id"],
            "value": "120",
            "reason": "Correction",
            "version": returned["version"],
            "calculation_details": "Verified total",
        },
    )
    replacement = admin.post(
        FLOW + f"/evidence/{evidence['id']}/replace",
        params={"filename": "updated.pdf"},
        content=b"%PDF-1.4\nUpdated",
    )
    assert replacement.status_code == 201, replacement.text
    updated = replacement.json()["data"]
    assert updated["document_version"] == 2
    resubmitted = post(
        admin, endpoint, {"action": "submit", "version": corrected["version"]}
    )
    assert resubmitted["workflow_status"] == "Resubmitted"
    login(admin, "officer@example.org")
    post(
        admin,
        FLOW + f"/evidence/{updated['id']}/verify",
        {"status": "Verified", "remarks": "Reviewed supporting calculation"},
    )
    approved = post(
        admin, endpoint, {"action": "approve", "version": resubmitted["version"]}
    )
    assert approved["workflow_status"] == "Approved" and approved["target_locked"]
    for format in ("pdf", "xlsx"):
        response = admin.get(FLOW + "/reports/export", params={"format": format})
        assert response.status_code == 200, response.text
        assert response.content.startswith(b"%PDF" if format == "pdf" else b"PK")
    login(admin, e1["employee_number"])
    assert (
        admin.post(
            BASE + f"/monthly/{row['id']}/evidence",
            params={
                "title": "Late proof",
                "filename": "late.pdf",
                "evidence_date": str(date.today()),
            },
            content=b"%PDF-1.4\nLate",
        ).status_code
        == 409
    )
    assert (
        admin.get(FLOW + f"/evidence/{evidence['id']}/download").content
        == b"%PDF-1.4\nEvidence"
    )
    history = admin.get(FLOW + f"/monthly/{row['id']}/history").json()["data"]
    assert [r["to_status"] for r in history] == [
        "Submitted",
        "Returned",
        "Resubmitted",
        "Approved",
    ]


def workbook(rows):
    b = Workbook()
    s = b.active
    s.append(
        [
            "KPA_CODE",
            "KPA_NAME",
            "KPA_UNIT",
            "MONTH_ACTUAL APRIL",
            "MONTH_ACTUAL MAY",
            "MONTH_ACTUAL JUNE",
            "FY",
            "DARPAN_DEPT_NAME",
        ]
    )
    for row in rows:
        s.append(row)
    output = io.BytesIO()
    b.save(output)
    return output.getvalue()


def test_source_import_preserves_codes_and_history_without_attribution(admin, db):
    content = workbook(
        [
            [
                "005003966",
                "Original description",
                "%",
                171.1,
                418.7,
                162.32,
                2027,
                "Projects",
            ]
        ]
    )
    response = admin.post(
        FLOW + "/workbook/preview",
        params={"filename": "original.xlsx"},
        content=content,
    )
    assert response.status_code == 200, response.text
    preview = response.json()["data"]
    assert not preview["payload"]["errors"]
    imported = post(admin, FLOW + f"/workbook/{preview['id']}/confirm", {})
    assert imported["created"] == 1
    kpa = db.scalar(select(KpaDefinition).where(KpaDefinition.code == "005003966"))
    assert (
        kpa.description == "Original description" and kpa.aggregation_method == "Manual"
    )
    assert db.scalar(select(MonthlyPerformance.id)) is None
    provenance = db.get(KpaWorkbookImport, preview["id"])
    assert (
        provenance.payload["rows"][0]["historical_actuals"]["MONTH_ACTUAL MAY"] == 418.7
    )
    assert admin.post(FLOW + f"/workbook/{preview['id']}/confirm").status_code == 409


def test_duplicate_workbook_rows_block_confirmation(admin):
    content = workbook(
        [
            ["5003980", "Monthly update", "%", 100, 100, 100, 2027, "Projects"],
            ["5003980", "Different description", "%", 100, 100, 100, 2027, "Projects"],
        ]
    )
    preview = admin.post(
        FLOW + "/workbook/preview",
        params={"filename": "duplicates.xlsx"},
        content=content,
    ).json()["data"]
    assert preview["payload"]["errors"]
    assert admin.post(FLOW + f"/workbook/{preview['id']}/confirm").status_code == 422


def test_three_projects_generate_scoped_kpas_without_duplicate_counting(admin, db):
    from app.models import (
        ProjectStatus,
        ProjectRole,
        EmployeeKpaPlan,
        EmployeeBusinessRole,
        ProjectActual,
    )

    e1, e2, role, kpa, legacy_mapping, plans, period = fixture_flow(admin)
    status = db.scalar(select(ProjectStatus).where(ProjectStatus.code == "ACTIVE"))
    project_roles = admin.get(BASE + "/project-masters/roles").json()["data"]["items"]
    # Only roles created in Users & Roles are offered; no built-in project roles.
    assert [r["name"] for r in project_roles] == ["Process Engineer"]
    project_role = db.get(ProjectRole, project_roles[0]["id"])
    unit = next(
        r
        for r in admin.get(BASE + "/units").json()["data"]["items"]
        if r["code"] == "NOS"
    )
    day = date.today().replace(day=1)
    projects = []
    source_codes = ["5003980", "5003984", "5003987"]
    for index, code in enumerate(source_codes):
        project = post(
            admin,
            BASE + "/projects",
            {
                "code": f"P{index}",
                "name": f"Source project {index}",
                "status_id": status.id,
                "reason": "Acceptance test project",
            },
        )
        definition = post(
            admin,
            BASE + "/directory",
            {
                "code": code,
                "name": f"Source KPA {code}",
                "unit_id": unit["id"],
                "evidence_required": True,
            },
        )
        post(
            admin,
            FLOW + "/project-mappings",
            {
                "project_id": project["id"],
                "kpa_id": definition["id"],
                "role_id": role["id"],
                "project_role_id": project_role.id,
            },
        )
        post(
            admin,
            BASE + "/project-assignments",
            {
                "employee_id": e1["id"],
                "project_id": project["id"],
                "role_id": project_role.id,
                "effective_from": str(day),
                "reason": "Three-project acceptance allocation",
            },
        )
        projects.append(project)
    assigned = admin.get(BASE + "/plans").json()["data"]["items"]
    project_plans = [
        p for p in assigned if p["employee_id"] == e1["id"] and p["project_id"]
    ]
    for project, code in zip(projects, source_codes):
        codes = {
            p["kpa_code"] for p in project_plans if p["project_id"] == project["id"]
        }
        assert code in codes
        assert not (set(source_codes) - {code}) & codes
    source_plan = next(p for p in project_plans if p["kpa_code"] == source_codes[0])
    m = post(
        admin,
        BASE + "/targets",
        {
            "plan_id": source_plan["id"],
            "period_id": period["id"],
            "value": "10",
            "reason": "Monthly plan",
        },
    )
    employee_login(admin, e1)
    mine = admin.get(BASE + "/plans").json()["data"]["items"]
    assert {p["project_id"] for p in mine if p["project_id"]} == {
        p["id"] for p in projects
    }
    assert {p["employee_id"] for p in mine} == {e1["id"]}
    updated = post(
        admin,
        BASE + "/actuals",
        {
            "plan_id": source_plan["id"],
            "period_id": period["id"],
            "value": "11",
            "reason": "Actual achievement",
            "version": m["version"],
        },
    )
    response = admin.post(
        BASE + f"/monthly/{m['id']}/evidence",
        params={
            "title": "Project evidence",
            "filename": "evidence.pdf",
            "evidence_date": str(date.today()),
        },
        content=b"%PDF-1.4\nProject evidence",
    )
    assert response.status_code == 201, response.text
    evidence = response.json()["data"]
    submitted = post(
        admin,
        FLOW + f"/monthly/{m['id']}/action",
        {"action": "submit", "version": updated["version"]},
    )
    login(admin, "admin@example.org")
    post(admin, FLOW + f"/evidence/{evidence['id']}/verify", {"status": "Verified"})
    approved = post(
        admin,
        FLOW + f"/monthly/{m['id']}/action",
        {"action": "approve", "version": submitted["version"]},
    )
    authoritative = post(
        admin,
        FLOW + "/project-actuals",
        {
            "source_monthly_id": m["id"],
            "value": "11",
            "remarks": "Verified single source for project achievement",
        },
    )
    assert authoritative["value"] == "11"
    assert (
        admin.post(
            FLOW + "/project-actuals",
            json={
                "source_monthly_id": m["id"],
                "value": "11",
                "remarks": "Duplicate attempt",
            },
        ).status_code
        == 409
    )
    dashboard = admin.get(FLOW + "/dashboard").json()["data"]
    assert dashboard["approved"] == 1
    assert len(dashboard["project_actuals"]) == 1
    assert dashboard["project_actuals"][0]["value"] == "11"
    employee_login_token = post(
        admin,
        "/api/v1/auth/login",
        {"identifier": e1["employee_number"], "password": "TestPassword!123"},
    )
    admin.headers["Authorization"] = "Bearer " + employee_login_token["access_token"]
    exported = admin.get(FLOW + "/reports/export", params={"format": "xlsx"})
    assert exported.status_code == 200 and exported.content.startswith(b"PK")


def add_officer(db, e1, e2):
    officer = db.get(Employee, e2["id"])
    db.get(Employee, e1["id"]).reporting_officer_id = officer.id
    # No "Reporting Officer" role any more: review rights follow from having a direct report.
    role = db.scalar(select(Role).where(Role.name == "Employee"))
    user = account_for(db,
        organization_id=officer.organization_id,
        employee_id=officer.id,
        email="reviewer@example.org",
        full_name="Reviewer",
        password_hash=hash_password("TestPassword!123"),
    )
    db.add(user)
    db.flush()
    db.add(UserRole(user_id=user.id, role_id=role.id, scope="self"))
    db.commit()


def test_removed_extra_features_are_unavailable(admin):
    assert admin.get(FLOW + "/actual-import/template").status_code == 404
    assert admin.get(FLOW + "/target-revisions").status_code == 404
    assert (
        admin.put(FLOW + "/plans/unused/weight", json={"weightage": "20"}).status_code
        == 404
    )


def test_formal_reviews_lock_and_reject_unconfigured_ratings(admin, db):
    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    add_officer(db, e1, e2)
    cycle = post(
        admin,
        "/api/v1/appraisal-cycles",
        {
            "name": "FY review test",
            "start_date": "2026-04-01",
            "end_date": "2027-03-31",
        },
    )
    employee_login(admin, e1)
    review = post(
        admin,
        FLOW + "/reviews",
        {
            "employee_id": e1["id"],
            "cycle_id": cycle["id"],
            "review_type": "Mid-Year",
            "self_assessment": "Evidence and achievements assessed",
            "action": "submit",
        },
    )
    assert review["status"] == "Submitted"
    login(admin, "reviewer@example.org")
    payload = {
        "employee_id": e1["id"],
        "cycle_id": cycle["id"],
        "review_type": "Mid-Year",
        "officer_comments": "Reviewed approved records",
        "action": "finalize",
        "version": review["version"],
        "rating": "Invented scale",
    }
    assert admin.post(FLOW + "/reviews", json=payload).status_code == 422
    payload["rating"] = None
    locked = post(admin, FLOW + "/reviews", payload)
    assert locked["status"] == "Finalized"
    payload["version"] = locked["version"]
    assert admin.post(FLOW + "/reviews", json=payload).status_code == 409
    assert admin.get(FLOW + f"/reviews/{locked['id']}/pdf").content.startswith(b"%PDF")


def test_configurable_role_and_weighted_ratio_rules(admin, db):
    from app.services.workflow import aggregate

    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    custom = post(
        admin,
        FLOW + "/security/roles",
        {"name": "Source Auditor", "permissions": ["performance.view"]},
    )
    assert (
        db.get(Role, custom["id"]).organization_id
        == db.get(Employee, e1["id"]).organization_id
    )
    rule = admin.put(
        FLOW + f"/kpa/{kpa['id']}/rules",
        json={
            "data_type": "Percentage",
            "minimum": 0,
            "maximum": 300,
            "variance_threshold": 80,
            "weights": {"2026-04": 1, "2026-05": 3},
            "version": kpa["version"],
        },
    )
    assert rule.status_code == 200, rule.text
    weighted = [
        {
            "month": "2026-04-01",
            "actual": "10",
            "validation_rules": {"weights": {"2026-04": 1, "2026-05": 3}},
        },
        {"month": "2026-05-01", "actual": "30"},
    ]
    assert aggregate(weighted, "actual", "Weighted") == "25"
    ratios = [{"actual": "1/2"}, {"actual": "3/4"}]
    assert (
        aggregate(ratios, "actual", "Ratio") == str(4 / 6 * 100)
        or abs(float(aggregate(ratios, "actual", "Ratio")) - (4 / 6 * 100)) < 1e-10
    )


def test_actual_matrix_requires_evidence_for_the_same_monthly_record(admin):
    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    rows = admin.get(BASE + "/monthly").json()["data"]["items"]
    row = next(r for r in rows if r["employee_id"] == e1["id"])
    other = next(r for r in rows if r["employee_id"] == e2["id"])
    payload = {
        "plan_id": row["plan_id"],
        "period_id": period["id"],
        "value": "0",
        "reason": "Evidence backed actual",
        "version": row["version"],
        "evidence_ids": [],
    }
    assert admin.post(BASE + "/actuals/evidenced", json=payload).status_code == 422

    def upload(record):
        result = admin.post(
            BASE + f"/monthly/{record['id']}/evidence",
            content=b"%PDF-1.4\nEvidence",
            params={
                "filename": "proof.pdf",
                "title": "Proof",
                "evidence_date": str(date.today()),
            },
            headers={"Content-Type": "application/octet-stream"},
        )
        assert result.status_code == 201, result.text
        return result.json()["data"]["id"]

    payload["evidence_ids"] = [upload(other)]
    assert admin.post(BASE + "/actuals/evidenced", json=payload).status_code == 422
    payload["evidence_ids"] = [upload(row)]
    saved = post(admin, BASE + "/actuals/evidenced", payload)
    assert saved["actual"] == "0"


def test_annual_matrix_drafts_evidence_preview_removal_and_employee_scope(admin, db):
    from openpyxl import load_workbook
    from app.models import PerformanceEvidence

    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    rows = admin.get(FLOW + "/monthly").json()["data"]["items"]
    own = next(r for r in rows if r["employee_id"] == e1["id"])
    other = next(r for r in rows if r["employee_id"] == e2["id"])
    cycle_id = own["cycle_id"]
    employee_login(admin, e1)
    assigned = admin.get(
        FLOW + "/assigned-plans", params={"cycle_id": cycle_id}
    ).json()["data"]["items"]
    assert {p["employee_id"] for p in assigned} == {e1["id"]}
    draft = post(
        admin,
        BASE + "/actuals",
        {
            "plan_id": own["plan_id"],
            "period_id": period["id"],
            "value": "7",
            "reason": "Draft without evidence",
            "version": own["version"],
        },
    )
    assert (
        admin.post(
            FLOW + f"/monthly/{own['id']}/action",
            json={"action": "submit", "version": draft["version"]},
        ).status_code
        == 422
    )
    response = admin.post(
        BASE + f"/monthly/{own['id']}/evidence",
        content=b"%PDF-1.4\nEvidence",
        params={
            "filename": "evidence.pdf",
            "title": "Evidence",
            "evidence_date": str(date.today()),
        },
    )
    assert response.status_code == 201, response.text
    file_id = response.json()["data"]["id"]
    assert (
        admin.get(FLOW + f"/evidence/{file_id}/preview")
        .headers["content-type"]
        .startswith("application/pdf")
    )
    files = admin.get(FLOW + f"/monthly/{own['id']}/evidence").json()["data"]
    assert files[0]["uploader"] and files[0]["can_delete"]
    assert admin.get(FLOW + f"/monthly/{other['id']}/evidence").status_code == 404
    assert (
        admin.get(
            FLOW + "/annual-matrix/export",
            params={"cycle_id": cycle_id, "employee_id": e2["id"]},
        ).status_code
        == 404
    )
    exported = admin.get(
        FLOW + "/annual-matrix/export",
        params={"cycle_id": cycle_id, "employee_id": e1["id"]},
    )
    assert exported.status_code == 200, exported.text
    sheet = load_workbook(io.BytesIO(exported.content)).active
    assert sheet.max_column == 40
    assert [sheet.cell(2, c).value for c in (5, 6, 7, 38, 39, 40)] == [
        "Target",
        "Actual",
        "Evidence",
        "Target",
        "Actual",
        "Evidence",
    ]
    assert sheet.cell(3, 6).value == "7" and sheet.cell(3, 7).value == "evidence.pdf"
    assert admin.delete(FLOW + f"/evidence/{file_id}").status_code == 200
    db.expire_all()
    from app.services.evidence_files import read_bytes  # soft delete keeps the file
    assert read_bytes(db.get(PerformanceEvidence, file_id)) == b"%PDF-1.4\nEvidence"
    assert (
        admin.get(FLOW + "/monthly").json()["data"]["items"][0]["evidence_count"] == 0
    )
    second = admin.post(
        BASE + f"/monthly/{own['id']}/evidence",
        content=b"%PDF-1.4\nEvidence",
        params={
            "filename": "evidence2.pdf",
            "title": "Evidence",
            "evidence_date": str(date.today()),
        },
    ).json()["data"]["id"]
    changed = post(
        admin,
        BASE + "/actuals",
        {
            "plan_id": own["plan_id"],
            "period_id": period["id"],
            "value": "8",
            "reason": "Reuse existing valid evidence",
            "version": draft["version"],
        },
    )
    submitted = post(
        admin,
        FLOW + f"/monthly/{own['id']}/action",
        {"action": "submit", "version": changed["version"]},
    )
    assert submitted["workflow_status"] == "Submitted"
    assert admin.delete(FLOW + f"/evidence/{second}").status_code == 409


def test_month_end_plus_five_employee_lock_and_admin_corrections(
    admin, db, monkeypatch
):
    from datetime import timedelta
    from app.services import performance as perf
    from app.models import AppraisalCycle, AppraisalPeriod, WorkflowEvent

    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    row = next(
        r
        for r in admin.get(FLOW + "/monthly").json()["data"]["items"]
        if r["employee_id"] == e1["id"]
    )
    deadline = perf.actual_edit_deadline(db.get(AppraisalPeriod, period["id"]))
    monkeypatch.setattr(perf, "today", lambda *_: deadline)
    employee_login(admin, e1)

    def entry(value):
        current = next(
            r
            for r in admin.get(FLOW + "/monthly").json()["data"]["items"]
            if r["id"] == row["id"]
        )
        return {
            "rows": [
                {
                    "plan_id": row["plan_id"],
                    "period_id": period["id"],
                    "value": value,
                    "version": current["version"],
                    "reason": "Monthly actual and evidence saved",
                }
            ]
        }

    assert admin.post(FLOW + "/monthly/save", json=entry("11")).status_code == 422

    def upload(name):
        return admin.post(
            BASE + f"/monthly/{row['id']}/evidence",
            params={
                "filename": name,
                "title": "Monthly proof",
                "evidence_date": row["month"],
                "correction": True,
            },
            content=b"%PDF-1.4\nProof",
        )

    evidence = upload("proof.pdf")
    assert evidence.status_code == 201, evidence.text
    evidence_id = evidence.json()["data"]["id"]
    saved = post(admin, FLOW + "/monthly/save", entry("11"))[0]
    assert saved["actual"] == "11" and saved["workflow_status"] == "Submitted"
    updated = post(admin, FLOW + "/monthly/save", entry("12"))[0]
    assert updated["actual"] == "12"
    db.expire_all()
    monthly = db.get(MonthlyPerformance, row["id"])
    monthly.workflow_status = "Approved"
    monthly.target_locked = True
    db.commit()
    assert post(admin, FLOW + "/monthly/save", entry("13"))[0]["actual"] == "13"
    assert db.scalar(
        select(WorkflowEvent.id).where(
            WorkflowEvent.monthly_id == row["id"],
            WorkflowEvent.from_status == "Approved",
        )
    )
    monkeypatch.setattr(perf, "today", lambda *_: deadline + timedelta(days=1))
    assert (
        admin.get(FLOW + "/monthly").json()["data"]["items"][0]["can_edit_actual"]
        is False
    )
    assert admin.post(FLOW + "/monthly/save", json=entry("14")).status_code == 409
    assert upload("late.pdf").status_code == 409
    assert (
        admin.delete(
            FLOW + f"/evidence/{evidence_id}", params={"correction": True}
        ).status_code
        == 409
    )
    login(admin, "admin@example.org")
    db.expire_all()
    db.get(AppraisalCycle, row["cycle_id"]).status = "Closed"
    db.commit()
    assert post(admin, FLOW + "/monthly/save", entry("15"))[0]["actual"] == "15"
    assert (
        admin.delete(
            FLOW + f"/evidence/{evidence_id}", params={"correction": True}
        ).status_code
        == 200
    )
    assert upload("admin-proof.pdf").status_code == 201
    assert post(admin, FLOW + "/monthly/save", entry("16"))[0]["actual"] == "16"


def test_edit_deadline_handles_calendar_month_ends():
    from types import SimpleNamespace
    from app.services.performance import actual_edit_deadline

    assert actual_edit_deadline(SimpleNamespace(end_date=date(2028, 2, 28))) == date(
        2028, 3, 5
    )
    assert actual_edit_deadline(SimpleNamespace(end_date=date(2026, 4, 30))) == date(
        2026, 5, 5
    )
    assert actual_edit_deadline(SimpleNamespace(end_date=date(2026, 12, 31))) == date(
        2027, 1, 5
    )


def test_single_save_is_atomic_for_multiple_actuals(admin):
    e1, e2, role, kpa, mapping, plans, period = fixture_flow(admin)
    rows = admin.get(FLOW + "/monthly").json()["data"]["items"]

    def upload(row):
        result = admin.post(
            BASE + f"/monthly/{row['id']}/evidence",
            content=b"%PDF-1.4\nProof",
            params={
                "filename": "proof.pdf",
                "title": "Proof",
                "evidence_date": row["month"],
                "correction": True,
            },
        )
        assert result.status_code == 201, result.text

    upload(rows[0])
    payload = {
        "rows": [
            {
                "plan_id": row["plan_id"],
                "period_id": row["period_id"],
                "value": str(20 + index),
                "version": row["version"],
                "reason": "Save all monthly actuals",
            }
            for index, row in enumerate(rows)
        ]
    }
    assert admin.post(FLOW + "/monthly/save", json=payload).status_code == 422
    assert all(
        row["actual"] is None
        for row in admin.get(FLOW + "/monthly").json()["data"]["items"]
    )
    upload(rows[1])
    saved = post(admin, FLOW + "/monthly/save", payload)
    assert len(saved) == 2 and {row["actual"] for row in saved} == {"20", "21"}
