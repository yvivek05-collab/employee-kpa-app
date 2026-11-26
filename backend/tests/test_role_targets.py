"""Role-Based Target Management: master lines, activation at 100% weightage, inheritance by role
holders, locks on employee-wise screens, revisions, exceptions, duplicates, Excel upload, audit."""
import io
from datetime import date

from openpyxl import load_workbook
from sqlalchemy import select

from app.models import (AnnualTarget, EmployeeKpaPlan, EmployeeRoleTarget, EmployeeTargetException, MonthlyPerformance,
                        RoleKpaTarget, RoleTargetAudit)
from test_foundation import employee
from test_performance import post, employee_login

BASE = "/api/v1/performance"
RT = BASE + "/targets/role"


def fy_bounds():
    today = date.today()
    start = date(today.year if today.month >= 4 else today.year - 1, 4, 1)
    return start, date(start.year + 1, 3, 31)


def setup(admin):
    start, end = fy_bounds()
    cycle = post(admin, "/api/v1/appraisal-cycles", {"name": f"FY {start.year}-{str(start.year + 1)[2:]}",
                                                      "start_date": str(start), "end_date": str(end)})
    unit = next(r for r in admin.get(BASE + "/units").json()["data"]["items"] if r["code"] == "NOS")
    k1 = post(admin, BASE + "/directory", {"code": "RT01", "name": "Projects commissioned on time", "unit_id": unit["id"], "evidence_required": True})
    k2 = post(admin, BASE + "/directory", {"code": "RT02", "name": "Safety inspections done", "unit_id": unit["id"], "evidence_required": False})
    k3 = post(admin, BASE + "/directory", {"code": "RT03", "name": "Projects commissioned in time", "unit_id": unit["id"], "evidence_required": False})
    post(admin, BASE + "/workflow/security/roles", {"name": "Commissioning Lead"})
    role = next(r for r in admin.get(BASE + "/roles").json()["data"]["items"] if r["name"] == "Commissioning Lead")
    e1 = post(admin, "/api/v1/employees", employee("RT001"))
    post(admin, BASE + "/role-assignments", {"employee_id": e1["id"], "role_id": role["id"], "effective_from": str(start),
                                              "reason": "Initial role allocation"})
    return cycle, role, k1, k2, k3, e1


def line(cycle, role, kpa, weight, value="10", **kw):
    return {"cycle_id": cycle["id"], "role_id": role["id"], "kpa_id": kpa["id"], "frequency": "Monthly", "target_type": "Number",
            "target_value": value, "weightage": str(weight), **kw}


def act(admin, key, action, **body):
    r = admin.post(f"{RT}/lines/{key}/action/{action}", json=body)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_master_activation_inheritance_locks_revision_and_exception(admin, db):
    cycle, role, k1, k2, k3, e1 = setup(admin)
    meta = admin.get(RT + "/meta").json()["data"]
    assert meta["access"]["manage"] and any(r["name"] == "Commissioning Lead" for r in meta["roles"])

    l1 = post(admin, RT + "/lines", line(cycle, role, k1, 60, "10"))
    # The same KPA for the same role, department and year is refused outright.
    dup = admin.post(RT + "/lines", json=line(cycle, role, k1, 10))
    assert dup.status_code == 409 and "cannot be added twice" in dup.json()["message"]
    l2 = post(admin, RT + "/lines", line(cycle, role, k2, 30, "4", frequency="Quarterly"))
    for key in (l1["id"], l2["id"]):
        act(admin, key, "submit")
        act(admin, key, "approve", remarks="ok")
    # Weightage 90%: activation is blocked without an authorised override.
    blocked = admin.post(RT + "/activate", json={"cycle_id": cycle["id"], "role_id": role["id"]})
    assert blocked.status_code == 409 and "90%" in blocked.json()["message"]
    act(admin, l2["id"], "return", remarks="Weightage must be 40")
    r = admin.put(f"{RT}/lines/{l2['id']}", json=line(cycle, role, k2, 40, "4", frequency="Quarterly"))
    assert r.status_code == 200, r.text
    act(admin, l2["id"], "submit")
    act(admin, l2["id"], "approve")
    done = admin.post(RT + "/activate", json={"cycle_id": cycle["id"], "role_id": role["id"]})
    assert done.status_code == 200, done.text

    # The role holder inherited both KPAs with weightage, approved annual target and locked monthly targets.
    links = list(db.scalars(select(EmployeeRoleTarget).where(EmployeeRoleTarget.employee_id == e1["id"])))
    assert {l.target_value for l in links} == {"10", "4"} and all(l.source == "Role" for l in links)
    p1 = db.scalar(select(EmployeeKpaPlan).where(EmployeeKpaPlan.employee_id == e1["id"], EmployeeKpaPlan.kpa_code == "RT01"))
    assert p1.weightage == "60"
    t = db.scalar(select(AnnualTarget).where(AnnualTarget.plan_id == p1.id))
    assert t.status == "Approved" and t.target == "10"
    months = list(db.scalars(select(MonthlyPerformance).where(MonthlyPerformance.plan_id == p1.id)))
    assert len(months) == 12 and all(m.target == "10" and m.target_locked for m in months)
    p2 = db.scalar(select(EmployeeKpaPlan).where(EmployeeKpaPlan.employee_id == e1["id"], EmployeeKpaPlan.kpa_code == "RT02"))
    quarterly = [m.target for m in db.scalars(select(MonthlyPerformance).where(MonthlyPerformance.plan_id == p2.id))]
    assert quarterly.count("4") == 4

    # Employee-wise screens cannot change inherited targets or weightage.
    w = admin.post(BASE + "/workflow/weightages", json={"employee_id": e1["id"], "cycle_id": cycle["id"],
                                                        "rows": [{"plan_id": p1.id, "weightage": "50"}, {"plan_id": p2.id, "weightage": "50"}]})
    assert w.status_code == 409
    saved = admin.post(BASE + "/targets/annual/save", json={"employee_id": e1["id"], "cycle_id": cycle["id"],
                                                             "items": [{"plan_id": p1.id, "target": "99"}]})
    assert saved.status_code == 200 and saved.json()["data"]["skipped"] == ["RT01"]
    rows = admin.get(BASE + "/targets/annual", params={"employee_id": e1["id"], "cycle_id": cycle["id"]}).json()["data"]["rows"]
    assert {r["source"] for r in rows} == {"Role"}

    # An employee assigned later inherits automatically.
    e2 = post(admin, "/api/v1/employees", employee("RT002"))
    post(admin, BASE + "/role-assignments", {"employee_id": e2["id"], "role_id": role["id"], "effective_from": str(date.today()),
                                              "reason": "Joined"})
    assert len(list(db.scalars(select(EmployeeRoleTarget).where(EmployeeRoleTarget.employee_id == e2["id"])))) == 2

    # Revision applied to all mapped employees after approval; history is versioned.
    rev = admin.post(f"{RT}/lines/{l1['id']}/revisions", json={"target_value": "12", "apply_mode": "all", "effective_from": str(date.today()),
                                                              "reason": "Board raised the commissioning target"})
    assert rev.status_code == 201, rev.text
    ok_ = admin.post(f"{RT}/revisions/{rev.json()['data']['id']}/approve", json={"remarks": "approved"})
    assert ok_.status_code == 200, ok_.text
    db.expire_all()
    assert db.get(RoleKpaTarget, l1["id"]).revision_no == 2
    assert {l.target_value for l in db.scalars(select(EmployeeRoleTarget).where(EmployeeRoleTarget.line_id == l1["id"]))} == {"12"}
    history = admin.get(f"{RT}/lines/{l1['id']}/history").json()["data"]
    assert [v["revision_no"] for v in history["versions"]] == [2, 1]

    # Exception: raised by HR, not yet recommended by the Reporting Manager; an authorised override is needed.
    exc = admin.post(RT + "/exceptions", json={"employee_id": e1["id"], "cycle_id": cycle["id"], "plan_id": p1.id, "revised_target": "8",
                                              "effective_from": str(date.today()), "reason": "Employee on long medical leave"})
    assert exc.status_code == 201, exc.text
    x = exc.json()["data"]
    assert x["status"] == "Pending Recommendation" and x["original_target"] == "12"
    assert admin.post(f"{RT}/exceptions/{x['id']}/approve", json={}).status_code == 409
    good = admin.post(f"{RT}/exceptions/{x['id']}/approve", json={"override_reason": "Reporting Manager post is vacant"})
    assert good.status_code == 200, good.text
    db.expire_all()
    link = db.scalar(select(EmployeeRoleTarget).where(EmployeeRoleTarget.plan_id == p1.id))
    assert link.source == "Exception" and link.target_value == "8"
    assert db.get(RoleKpaTarget, l1["id"]).target_value == "12"  # the master is untouched
    assert db.get(EmployeeTargetException, x["id"]).approval_ref.startswith("EXC-")

    # Audit trail, dashboard and reports.
    actions = {a.action for a in db.scalars(select(RoleTargetAudit))}
    assert {"line.created", "line.approve", "line.activated", "employee.inherited", "revision.approve", "exception.approve"} <= actions
    dash = admin.get(RT + "/dashboard", params={"cycle_id": cycle["id"]}).json()["data"]
    pm = next(r for r in dash["role_status"] if r["role"] == "Commissioning Lead")
    assert pm["flags"] == ["OK"] and pm["covered"] == 2
    for kind in ("role_status", "exceptions", "revisions", "audit", "achievement_employee"):
        assert admin.get(f"{RT}/reports/{kind}.xlsx", params={"cycle_id": cycle["id"]}).status_code == 200

    # The employee sees inherited targets but cannot open the master.
    employee_login(admin, e1)
    mine = admin.get(RT + "/my", params={"cycle_id": cycle["id"]}).json()["data"]
    assert {r["kpa_code"] for r in mine["rows"]} == {"RT01", "RT02"}
    assert admin.get(RT + "/lines", params={"cycle_id": cycle["id"]}).status_code == 403


def test_duplicate_warning_needs_override_and_formula_is_checked(admin, db):
    cycle, role, k1, k2, k3, e1 = setup(admin)
    post(admin, RT + "/lines", line(cycle, role, k1, 50))
    check = admin.post(RT + "/lines/check", json=line(cycle, role, k3, 50)).json()["data"]
    assert any("Similar KPA" in w for w in check["warnings"])
    refused = admin.post(RT + "/lines", json=line(cycle, role, k3, 50))
    assert refused.status_code == 409 and "override reason" in refused.json()["message"]
    saved = admin.post(RT + "/lines", json=line(cycle, role, k3, 50, override_reason="Different scope: in-house vs EPC projects"))
    assert saved.status_code == 201, saved.text
    assert saved.json()["data"]["duplicate_override"]
    bad = admin.post(RT + "/lines", json=line(cycle, role, k2, 10, target_type="Formula", measurement_method="[Actual] / ("))
    assert bad.status_code == 422 and "formula" in bad.json()["message"].lower()
    good = admin.post(RT + "/lines", json=line(cycle, role, k2, 10, target_type="Formula", measurement_method="[Actual] / [Target] * 100"))
    assert good.status_code == 201, good.text
    text_for_number = admin.post(RT + "/lines", json=line(cycle, role, k2, 10, value="about ten"))
    assert text_for_number.status_code in (409, 422)


def test_excel_upload_row_results_and_error_report(admin, db):
    cycle, role, k1, k2, k3, e1 = setup(admin)
    book = load_workbook(io.BytesIO(admin.get(RT + "/template.xlsx").content))
    ws = book["Role-KPA-Targets"]
    ws.delete_rows(2)
    start, _ = fy_bounds()
    common = [cycle["name"], "All", "Commissioning Lead"]
    ws.append(common + ["RT01", "", "On-time commissioning", "Monthly", "Number", 5, "Nos", 70, "", "Mandatory", start.strftime("%d-%m-%Y"), None, None])
    ws.append(common[:2] + ["Nobody", "RT02", "", "", "Monthly", "Number", 5, "", 30, "", "", start, None, None])
    ws.append(common + ["RT01", "", "", "Monthly", "Number", 5, "", 30, "", "", start, None, None])
    ws.append(common + ["RT02", "", "", "Weekly", "Number", 5, "", 30, "", "", start, None, None])
    stream = io.BytesIO()
    book.save(stream)
    body = stream.getvalue()
    dry = admin.post(RT + "/upload", params={"filename": "targets.xlsx", "dry_run": "true"}, content=body)
    assert dry.status_code == 200, dry.text
    assert dry.json()["data"]["success"] == 1 and dry.json()["data"]["errors"] == 3
    assert db.scalar(select(RoleKpaTarget.id)) is None
    real = admin.post(RT + "/upload", params={"filename": "targets.xlsx"}, content=body).json()["data"]
    statuses = {r["row"]: (r["status"], r["errors"]) for r in real["results"]}
    assert statuses[2][0] == "Created"
    assert "Users & Roles" in statuses[3][1][0]
    assert "Duplicate of row 2" in statuses[4][1][0]
    assert "Target Frequency" in statuses[5][1][0]
    report = admin.get(f"{RT}/uploads/{real['id']}/report.xlsx")
    assert report.status_code == 200
    rows = list(load_workbook(io.BytesIO(report.content)).active.iter_rows(values_only=True))
    assert len(rows) == 4 and rows[0][:3] == ("Row", "Status", "Errors")
    assert admin.get(RT + "/export.xlsx", params={"cycle_id": cycle["id"]}).status_code == 200


def test_hr_access_from_users_and_roles(admin, db):
    cycle, role, k1, k2, k3, e1 = setup(admin)
    access = admin.get(RT + "/access").json()["data"]
    pm_role = next(r for r in access["roles"] if r["name"] == "Commissioning Lead")
    r = admin.put(f"{RT}/access/{pm_role['id']}", json={"codes": ["targets.rkt.manage"]})
    assert r.status_code == 200, r.text
    assert admin.put(f"{RT}/access/{pm_role['id']}", json={"codes": ["bogus"]}).status_code == 422
    assert {a.action for a in db.scalars(select(RoleTargetAudit))} >= {"access.saved"}
