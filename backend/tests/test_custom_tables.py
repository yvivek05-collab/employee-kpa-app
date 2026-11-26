"""Custom Table Builder: safe formulas, rules, versioning, permissions and the append-only audit."""
from datetime import date
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app.models import CustomTableAudit, CustomTableRow
from app.services import custom_formula as F
from app.services import custom_rules as R
from test_foundation import employee
from test_performance import post

API = "/api/v1/custom-tables"
SECURITY = "/api/v1/performance/workflow/security"


def ok(response, code=200):
    assert response.status_code == code, response.text
    return response.json()["data"]


# ------------------------------------------------------------------ formula engine
def headers():
    return {"approved cost": "a", "actual expenditure": "b", "planned": "p", "actual": "q", "status": "s"}


def calc(text, rows=None, index=0, today=date(2026, 11, 17)):
    compiled = F.compile_formula(text, headers())
    return F.evaluate(compiled.ast, F.Context(rows or [{}], today), index)


def test_formula_arithmetic_functions_and_dates():
    row = [{"a": 1000.0, "b": 250.5, "p": date(2026, 1, 1), "q": date(2026, 1, 11), "s": "Completed"}]
    assert calc("[Approved Cost] - [Actual Expenditure]", row) == 749.5
    assert calc("=ROUND(([Approved Cost]-[Actual Expenditure])/[Approved Cost]*100, 1)", row) == 75.0
    assert calc("[Actual] - [Planned]", row) == 10
    assert calc("DAYS([Actual], [Planned])", row) == 10
    assert calc('IF([Status] = "completed", 1, 0)', row) == 1
    assert calc("50% * 10") == 5
    assert calc("ROUND(2.5, 0)") == 3  # Excel rounds halves away from zero
    assert calc("MAX(1, 7, 3) + MIN(4, 2) + SUM(1, 2) + AVERAGE(2, 4)") == 15
    assert calc('"A" & 1 & CONCAT("b", "c")') == "A1bc"
    assert calc("IFERROR(1/0, -1)") == -1
    with pytest.raises(F.EvalError):
        calc("1/0")
    # blank cells count as 0; a date minus a blank date has no answer yet
    assert calc("[Approved Cost] + 5", [{}]) == 5
    assert calc("[Actual] - [Planned]", [{"p": date(2026, 1, 1)}]) is None
    # whole-column totals and other rows
    rows = [{"a": 10.0}, {"a": 30.0}]
    assert calc("COLSUM([Approved Cost])", rows) == 40
    assert calc("[Approved Cost]@1 + [Approved Cost]@PREV", rows, index=1) == 20


@pytest.mark.parametrize("text, message", [
    ("[Nope] + 1", "does not exist"), ("SUM(1,", "ends too early"), ("1 +* 2", "Unexpected"),
    ("FOO(1)", "Unknown function"), ('__import__("os")', "Unknown function"), ("ROUND()", "takes"),
    ("COLSUM(1)", "column reference"), ("'x'", "Unexpected character"), ("", "empty"),
])
def test_formula_errors_are_clear_and_nothing_is_executed(text, message):
    with pytest.raises(F.FormulaError) as e:
        F.compile_formula(text, headers())
    assert message.lower() in str(e.value).lower()


def test_circular_formulas_are_rejected():
    d = R.normalize({"columns": [
        {"key": "x", "header": "X", "type": "formula", "formula": "[Y] + 1"},
        {"key": "y", "header": "Y", "type": "formula", "formula": "[X] + 1"}]})
    errors, _ = R.validate(d)
    assert any("Circular" in e["message"] for e in errors)


# ------------------------------------------------------------------ rules
def definition():
    return {
        "columns": [
            {"key": "cost", "header": "Approved Cost", "type": "currency", "min": 0, "required": True},
            {"key": "spent", "header": "Actual Expenditure", "type": "currency"},
            {"key": "bal", "header": "Balance", "type": "formula", "formula": "[Approved Cost] - [Actual Expenditure]", "result_type": "currency", "aggregate": "sum"},
            {"key": "status", "header": "Status", "type": "dropdown", "options": ["Open", "Completed"]},
            {"key": "target", "header": "Target Date", "type": "date"},
            {"key": "done", "header": "Actual Completion Date", "type": "date"},
            {"key": "reason", "header": "Delay Reason", "type": "longtext"},
            {"key": "ref", "header": "Ref No", "type": "text", "unique": True},
            {"key": "rm_note", "header": "Manager Remark", "type": "text", "edit_roles": ["reporting_manager"]},
        ],
        "cell_rules": [
            {"name": "Completion date needed", "when": {"items": [{"field": "status", "op": "eq", "value": "Completed"}]}, "columns": ["done"], "effect": "mandatory"},
            {"name": "Delay reason after target", "when": {"items": [{"field": "target", "op": "date_passed"}]}, "columns": ["reason"], "effect": "show_only"},
        ],
        "formats": [{"name": "Overspent", "when": {"items": [{"field": "bal", "op": "lt", "value": 0}]}, "columns": ["bal"], "color": "red"}],
        "alerts": [{"name": "Delayed", "level": "red", "when": {"match": "all", "items": [{"field": "target", "op": "date_passed"}, {"field": "done", "op": "empty"}]}}],
        "settings": {"workflow": True},
    }


def test_rules_formatting_and_alerts_on_rows():
    d = R.normalize(definition())
    assert R.validate(d)[0] == []
    rows = [{"data": {"cost": 100, "spent": 150, "status": "Completed", "target": "2026-01-01"}, "status": "Draft"},
            {"data": {"cost": 100, "spent": 10, "target": "2027-01-01"}, "status": "Draft"}]
    first, second = R.evaluate_rows(d, rows, date(2026, 11, 17))
    assert first["values"]["bal"] == -50
    assert first["issues"]["done"] == "required"
    assert first["cell_styles"]["bal"]["bg"] == R.COLORS["red"][0]
    assert first["alerts"] and not second["alerts"]
    assert not first["cells"]["reason"]["hidden"] and second["cells"]["reason"]["hidden"]
    assert first["cells"]["bal"]["ro"]  # formulas are read-only
    assert first["cells"]["rm_note"]["ro"]  # only the reporting manager may edit
    approved = R.evaluate_rows(d, [{**rows[1], "status": "Approved"}], date(2026, 11, 17))[0]
    assert approved["cells"]["cost"]["ro"]  # approved rows are locked


def test_rename_rewrites_formula_references():
    old = R.normalize(definition())
    new = R.normalize(definition())
    new["columns"][0]["header"] = "Sanctioned Cost"
    new = R.rewrite_renames(old, new)
    assert new["columns"][2]["formula"] == "[Sanctioned Cost] - [Actual Expenditure]"


# ------------------------------------------------------------------ API
def make_table(admin, code="CAPEX-MIS", workflow=True):
    t = ok(admin.post(API, json={"code": code, "name": "CAPEX MIS", "menu": "monitoring.capex", "scope": "common"}), 201)
    d = definition()
    d["settings"]["workflow"] = workflow
    saved = ok(admin.put(f"{API}/{t['id']}/definition", json={"definition": d}))
    assert saved["validation"]["errors"] == []
    ok(admin.post(f"{API}/{t['id']}/publish", json={}))
    return t


def user_with_role(admin, number, role_name):
    role = post(admin, SECURITY + "/roles", {"name": role_name})
    emp = post(admin, "/api/v1/employees", employee(number))
    post(admin, "/api/v1/accounts", {"employee_id": emp["id"], "password": "TestPassword!123", "role_id": role["id"], "scope": "self"})
    c = TestClient(app, headers={"Origin": "http://localhost:5173"})
    token = post(c, "/api/v1/auth/login", {"identifier": number, "password": "TestPassword!123"})["access_token"]
    c.headers["Authorization"] = "Bearer " + token
    return c, role


def test_table_lifecycle_rows_versions_and_audit(admin, db):
    t = make_table(admin)
    tid = t["id"]
    # code is unique
    assert admin.post(API, json={"code": "capex-mis", "name": "x", "menu": "reports.custom"}).status_code == 409
    # add rows: type and range checks, unique, mandatory deferred to submit when workflow is on
    assert admin.post(f"{API}/{tid}/rows", json={"data": {"cost": "abc"}}).status_code == 422
    assert admin.post(f"{API}/{tid}/rows", json={"data": {"cost": -1}}).status_code == 422
    r1 = ok(admin.post(f"{API}/{tid}/rows", json={"data": {"cost": 1000, "spent": 400, "ref": "A1", "status": "Completed"}}), 201)
    assert "unique" in admin.post(f"{API}/{tid}/rows", json={"data": {"cost": 5, "ref": "a1"}}).json()["message"]
    rows = ok(admin.get(f"{API}/{tid}/rows"))
    assert rows["rows"][0]["values"]["bal"] == 600
    # submit needs the conditional mandatory field
    refused = admin.post(f"{API}/{tid}/rows/{r1['id']}/action", json={"action": "submit"})
    assert refused.status_code == 422 and "Actual Completion Date" in refused.json()["message"]
    lock = rows["rows"][0]["lock"]
    ok(admin.put(f"{API}/{tid}/rows/{r1['id']}", json={"data": {"done": "2026-11-01"}, "lock": lock, "reason": "Completed"}))
    ok(admin.post(f"{API}/{tid}/rows/{r1['id']}/action", json={"action": "submit"}))
    ok(admin.post(f"{API}/{tid}/rows/{r1['id']}/action", json={"action": "approve"}))
    # approved rows are locked
    assert admin.put(f"{API}/{tid}/rows/{r1['id']}", json={"data": {"cost": 1}}).status_code == 422
    # a structure change to a published table: draft first, then confirmed publish with reason = v2
    d = ok(admin.get(f"{API}/{tid}"))["published"]
    d["columns"] = [c for c in d["columns"] if c["key"] != "spent"]  # removing a column retires it
    d["columns"].append({"header": "Remarks", "type": "text"})
    next(c for c in d["columns"] if c["key"] == "bal")["formula"] = "[Approved Cost]"
    saved = ok(admin.put(f"{API}/{tid}/definition", json={"definition": d}))
    assert any(c["key"] == "spent" and c["retired"] for c in saved["draft"]["columns"])
    assert admin.post(f"{API}/{tid}/publish", json={}).status_code == 409  # needs confirmation
    assert admin.post(f"{API}/{tid}/publish", json={"confirm": True}).status_code == 422  # needs a reason
    ok(admin.post(f"{API}/{tid}/publish", json={"confirm": True, "reason": "Spent column moved to ERP"}))
    detail = ok(admin.get(f"{API}/{tid}"))
    assert detail["current_version"] == 2 and [v["status"] for v in detail["versions"]] == ["Published", "Superseded"]
    # existing data is untouched
    row = db.get(CustomTableRow, r1["id"])
    db.refresh(row)
    assert row.data["spent"] == 400
    # bad formula blocks publishing with a clear message
    d = detail["published"]
    next(c for c in d["columns"] if c["key"] == "bal")["formula"] = "[Unknown] + 1"
    ok(admin.put(f"{API}/{tid}/definition", json={"definition": d}))
    bad = admin.post(f"{API}/{tid}/publish", json={"confirm": True, "reason": "test"})
    assert bad.status_code == 422 and "does not exist" in bad.json()["message"]
    ok(admin.post(f"{API}/{tid}/discard-draft"))
    # delete is soft and needs a reason; a published table cannot be deleted, only archived
    r2 = ok(admin.post(f"{API}/{tid}/rows", json={"data": {"cost": 5}}), 201)
    assert admin.post(f"{API}/{tid}/rows/{r2['id']}/delete", json={}).status_code == 422
    ok(admin.post(f"{API}/{tid}/rows/{r2['id']}/delete", json={"reason": "Duplicate entry"}))
    assert db.get(CustomTableRow, r2["id"]) is not None
    assert admin.post(f"{API}/{tid}/status", json={"action": "delete", "reason": "not needed"}).status_code == 409
    ok(admin.post(f"{API}/{tid}/status", json={"action": "archive", "reason": "Year closed"}))
    assert admin.post(f"{API}/{tid}/rows", json={"data": {"cost": 5}}).status_code == 409
    # audit trail
    actions = {e["action"] for e in ok(admin.get(f"{API}/{tid}/audit"))}
    assert {"table_created", "published", "row_added", "row_edited", "row_submit", "row_approve", "row_deleted", "table_archive"} <= actions
    edit = next(e for e in ok(admin.get(f"{API}/{tid}/audit?row_id={r1['id']}")) if e["action"] == "row_edited")
    assert edit["field"] == "Actual Completion Date" and edit["new"] == "2026-11-01" and edit["reason"] == "Completed"
    assert db.scalar(select(CustomTableAudit).where(CustomTableAudit.action == "published")).user_role


def test_draft_table_can_be_deleted_and_duplicated(admin):
    t = ok(admin.post(API, json={"code": "DPR-X", "name": "DPR X", "menu": "monitoring.dpr"}), 201)
    copy = ok(admin.post(f"{API}/{t['id']}/duplicate", json={"code": "DPR-Y", "name": "DPR Y"}), 201)
    assert copy["status"] == "Draft"
    ok(admin.post(f"{API}/{t['id']}/status", json={"action": "delete", "reason": "Created by mistake"}))
    assert admin.get(f"{API}/{t['id']}").status_code == 404


def test_permissions_by_role_and_structure_is_admin_only(admin):
    t = make_table(admin, "PRJ-TRACK", workflow=False)
    tid = t["id"]
    clerk, clerk_role = user_with_role(admin, "CT0001", "Data Entry Clerk")
    viewer, viewer_role = user_with_role(admin, "CT0002", "Viewer")
    # no rights yet: not in the menu, cannot open
    assert ok(clerk.get(f"{API}/menu")) == []
    assert clerk.get(f"{API}/{tid}/rows").status_code == 403
    assert admin.put(f"{API}/{tid}/permissions", json={"permissions": {"role:nope": ["view"]}}).status_code == 422
    ok(admin.put(f"{API}/{tid}/permissions", json={"permissions": {
        f"role:{clerk_role['id']}": ["add", "edit"], f"role:{viewer_role['id']}": ["view", "export"]}}))
    assert [m["path"] for m in ok(clerk.get(f"{API}/menu"))] == ["/monitoring/custom/PRJ-TRACK"]
    row = ok(clerk.post(f"{API}/{tid}/rows", json={"data": {"cost": 10}}), 201)
    assert viewer.post(f"{API}/{tid}/rows", json={"data": {"cost": 10}}).status_code == 403
    assert viewer.post(f"{API}/{tid}/rows/{row['id']}/delete", json={"reason": "nope"}).status_code == 403
    assert len(ok(viewer.get(f"{API}/{tid}/rows"))["rows"]) == 1
    # only the reporting manager may write the manager remark
    assert clerk.put(f"{API}/{tid}/rows/{row['id']}", json={"data": {"rm_note": "x"}}).status_code == 422
    # normal users never change structure, permissions or publish
    d = ok(admin.get(f"{API}/{tid}"))["published"]
    assert clerk.put(f"{API}/{tid}/definition", json={"definition": d}).status_code == 403
    assert clerk.put(f"{API}/{tid}/permissions", json={"permissions": {}}).status_code == 403
    assert clerk.post(f"{API}/{tid}/publish", json={}).status_code == 403
    assert clerk.post(API, json={"code": "MINE", "name": "x", "menu": "reports.custom"}).status_code == 403
    # export
    assert clerk.post(f"{API}/{tid}/export", json={"format": "xlsx"}).status_code == 403
    xlsx = viewer.post(f"{API}/{tid}/export", json={"format": "xlsx"})
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    pdf = viewer.post(f"{API}/{tid}/export", json={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_configure_right_changes_only_formatting(admin):
    t = make_table(admin, "CFG", workflow=False)
    tid = t["id"]
    cfg, role = user_with_role(admin, "CT0003", "MIS Officer")
    ok(admin.put(f"{API}/{tid}/permissions", json={"permissions": {f"role:{role['id']}": ["view", "configure"]}}))
    d = ok(cfg.get(f"{API}/{tid}"))["published"]
    d["formats"][0]["color"] = "amber"
    ok(cfg.put(f"{API}/{tid}/definition", json={"definition": d}))
    ok(cfg.post(f"{API}/{tid}/publish", json={"confirm": True, "reason": "Amber is clearer"}))
    d["columns"][0]["header"] = "Changed"
    assert cfg.put(f"{API}/{tid}/definition", json={"definition": d}).status_code == 403


def test_bulk_paste_and_import(admin):
    t = make_table(admin, "BULK", workflow=False)
    tid = t["id"]
    checked = ok(admin.post(f"{API}/{tid}/rows/bulk", json={"rows": [{"data": {"cost": 1}}, {"data": {"cost": "x"}}]}))
    assert [r["ok"] for r in checked["results"]] == [True, False] and checked["saved"] == 0
    saved = ok(admin.post(f"{API}/{tid}/rows/bulk", json={"commit": True, "rows": [{"data": {"cost": 1}}, {"data": {"cost": "x"}}]}))
    assert saved["saved"] == 1
    template = admin.get(f"{API}/{tid}/template")
    assert template.status_code == 200
    import io
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(["Approved Cost", "Target Date", "Unknown"])
    wb.active.append([250, "05-12-2026", "z"])
    buf = io.BytesIO()
    wb.save(buf)
    parsed = ok(admin.post(f"{API}/{tid}/import", content=buf.getvalue()))
    assert parsed["unknown_headers"] == ["Unknown"]
    assert parsed["rows"][0]["data"] == {"cost": 250, "target": "2026-12-05"}
