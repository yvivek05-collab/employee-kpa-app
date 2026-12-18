"""Project MM revised hierarchical structure (2026-11-28): registration → stage milestones → dynamic estimate
(with final freeze and authorised revision) → A/T Register (fetched values, duplicates) → Indent Summary / MIS."""
from datetime import date, timedelta
from test_performance import post
from test_foundation import employee

B = "/api/v1/mm/chain"


def setup(admin):
    plant = post(admin, "/api/v1/organization-nodes", {"kind": "plant", "code": "PX", "name": "Plant X"})
    dept = post(admin, "/api/v1/organization-nodes", {"kind": "department", "code": "MECH", "name": "Mechanical", "parent_id": plant["id"]})
    spoc_dept = post(admin, "/api/v1/organization-nodes", {"kind": "department", "code": "COMML", "name": "Projects Comml", "parent_id": plant["id"]})
    spoc = post(admin, "/api/v1/employees", employee("SP99", plant_id=plant["id"], department_id=spoc_dept["id"]))
    return dept, spoc_dept, spoc


def reg_body(dept, spoc_dept, spoc, **kw):
    body = dict(indent_no="PR-1001", name="Blast furnace pump house", description="Replacement of pumps", indenting_department_id=dept["id"],
                spoc_department_id=spoc_dept["id"], spoc_employee_id=spoc["id"], project_type="Plant AMR", sanction_type="AMR",
                basic_estimate="1000000.00", gst_category="Standard", received_date=(date.today() - timedelta(days=30)).isoformat())
    body.update(kw)
    return body


def test_full_chain(admin):
    dept, spoc_dept, spoc = setup(admin)
    meta = admin.get(B + "/meta").json()["data"]
    assert meta["gst"] == [{"category": "Standard", "rate": 18.0}]
    assert [len(s["items"]) for s in meta["stageMaster"]] == [6, 9, 19, 4]  # 38 items
    assert meta["stageMaster"][3]["items"][1]["name"] == "EC Meeting" and meta["stageMaster"][3]["items"][3]["no"] == "38"
    spocs = admin.get(B + "/spoc", params={"department_id": spoc_dept["id"]}).json()["data"]
    assert [s["id"] for s in spocs] == [spoc["id"]]

    p = post(admin, B + "/projects", reg_body(dept, spoc_dept, spoc))
    pid = p["project_id"]
    assert p["sl_no"] == 1 and p["reg_no"] and p["spoc_name"] and p["indenting_department"] == "Mechanical"
    assert p["estimate"]["net"] == 1000000.0 and p["estimate"]["gross"] == 1180000.0 and p["estimate"]["source"] == "Basic Estimate"
    assert p["current_activity"]["no"] == "1" and p["monitoring_stage"] == "Under Formulation"
    # Duplicate Indent / PR No.
    assert admin.post(B + "/projects", json=reg_body(dept, spoc_dept, spoc, indent_no="pr-1001")).status_code == 409

    past = (date.today() - timedelta(days=10)).isoformat()
    target = (date.today() - timedelta(days=5)).isoformat()
    r = admin.put(B + f"/projects/{pid}/milestones", json={"values": [
        {"key": "acceptance_assignment_consultant", "target": target, "actual": past},
        {"key": "submission_fr_ts_eligibility", "target": target},
        {"key": "formulation_amount", "amount": "1200000"}]})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["estimate"]["net"] == 1200000.0 and d["estimate"]["source"] == "Formulation Amount"
    item2 = d["stages"][0]["items"][1]
    assert item2["status"] == "Overdue" and item2["delay_days"] == 5 and d["overdue"] == 1
    # Later stages win: Stage-I, Firmed-up.
    d = admin.put(B + f"/projects/{pid}/milestones", json={"values": [{"key": "stage1_cost", "amount": "1300000"},
                                                                      {"key": "firming_up_cost", "amount": "1250000"},
                                                                      {"key": "uploading_nit", "actual": past},
                                                                      {"key": "opening_offers", "target": past, "actual": past}]}).json()["data"]
    assert d["estimate"]["net"] == 1250000.0 and d["nit_date"] == past and d["act_tod"] == past and d["sch_tod"] == past
    assert admin.put(B + f"/projects/{pid}/milestones", json={"values": [{"key": "uploading_nit", "actual": (date.today() + timedelta(days=2)).isoformat()}]}).status_code == 422

    # A/T Register fetches the registration and the dynamic estimate.
    vendor = post(admin, B + "/vendors", {"name": "Acme Engineering", "gstin": "21AAACA1234A1Z5", "msme": "Yes", "mobile": "9999999999"})
    other = post(admin, B + "/vendors", {"name": "Beta Works", "msme": "No"})
    at = dict(indent_no="x", indenting_department="x", tender_no="T-1", tender_date=past, bidding_type="2 Part", last_receipt_date=past,
              description="xxx", estimate_net="1", estimate_gross="1", sanction_type="AMR", tender_mode="OTE", bids_received=3,
              project_id=pid, vendor_id=vendor["id"], l1_vendor_id=other["id"], order_net="1000000", bid_validity_date=target)
    rec = post(admin, "/api/v1/mm/records", at)
    assert rec["indent_no"] == "PR-1001" and rec["estimate_net"] == 1250000.0 and rec["contractor"] == "Acme Engineering"
    assert rec["order_gross"] == 1180000.0 and rec["l1_awarded"] == "No" and rec["savings_estimate"] == 250000.0
    assert rec["vendor_msme"] == "Yes" and rec["nit_date"] == past
    assert admin.post("/api/v1/mm/records", json={**at, "tender_no": "T-2"}).status_code == 409  # duplicate indent
    at2 = {**at, "project_id": None, "indent_no": "PR-OTHER", "tender_no": "T-1"}
    assert admin.post("/api/v1/mm/records", json=at2).status_code == 409  # duplicate tender

    # Stage-II Cost freezes the estimate; changes need an approved revision.
    d = admin.put(B + f"/projects/{pid}/milestones", json={"values": [{"key": "stage2_cost", "amount": "1240000"}]}).json()["data"]
    assert d["estimate"]["frozen"] and d["estimate"]["net"] == 1240000.0
    assert admin.put(B + f"/projects/{pid}/milestones", json={"values": [{"key": "stage2_cost", "amount": "1300000"}]}).status_code == 409
    assert admin.put(B + f"/projects/{pid}/milestones", json={"values": [{"key": "formulation_amount", "amount": "999"}]}).json()["data"]["estimate"]["net"] == 1240000.0
    rev = post(admin, B + f"/projects/{pid}/revisions", {"new_value": "1260000", "reason": "Scope addition approved"})
    assert admin.post(B + f"/projects/{pid}/revisions", json={"new_value": "1270000", "reason": "Second request"}).status_code == 409
    dec = post(admin, B + f"/revisions/{rev['id']}/decide", {"approve": True, "note": "OK"})
    assert dec["status"] == "Approved"
    d = admin.get(B + f"/projects/{pid}").json()["data"]
    assert d["estimate"]["net"] == 1260000.0 and d["history"][0]["action"] == "Revision approved"
    assert admin.get(f"/api/v1/mm/records/{rec['id']}").json()["data"]["estimate_net"] == 1260000.0

    # GST Master revision refreshes the gross of unfrozen projects only.
    p2 = post(admin, B + "/projects", reg_body(dept, spoc_dept, spoc, indent_no="PR-2002", basic_estimate="100.00"))
    post(admin, B + "/gst", {"category": "Standard", "rate": "12", "effective_from": date.today().isoformat(), "reason": "Notified change"})
    assert admin.get(B + f"/projects/{p2['project_id']}").json()["data"]["estimate"]["gross"] == 112.0
    assert admin.get(B + f"/projects/{pid}").json()["data"]["estimate"]["gross"] == 1486800.0  # frozen at 18%

    summ = admin.get(B + "/summary").json()["data"]
    assert [r["indent_no"] for r in summ["rows"]] == ["PR-1001", "PR-2002"]
    assert summ["rows"][0]["bid_validity_date"] == target and summ["rows"][0]["estimate_net"] == 1260000.0
    assert admin.get(B + "/summary/export").status_code == 200
    tl = admin.get(B + "/timeline").json()["data"]
    assert tl["totals"]["projects"] == 2 and tl["totals"]["frozen"] == 1 and tl["projects"][0]["items"][0]["planned"] == target


def test_manual_itc_and_tender_modes(admin):
    dept, spoc_dept, spoc = setup(admin)
    modes_url = "/api/v1/mm/tender-modes"
    assert admin.put(modes_url, json={"modes": ["MoU", "Custom"]}).is_success
    body = reg_body(dept, spoc_dept, spoc, basic_estimate="100.05", estimate_itc="2.06", tender_mode="Custom")
    del body["gst_category"]
    project = post(admin, B + "/projects", body)
    assert project["estimate"]["initial_gross"] == project["estimate"]["gross"] == 102.11
    assert project["tender_mode"] == "Custom"
    assert admin.put(modes_url, json={"modes": ["MoU"]}).is_success
    assert admin.get(B + "/meta").json()["data"]["tenderModes"] == ["MoU"]
    assert admin.get(B + "/projects/" + project["project_id"]).json()["data"]["tender_mode"] == "Custom"
    assert admin.post(B + "/projects", json={**body, "indent_no": "PR-1002"}).status_code == 422


def test_project_reference_switches_after_stage_two():
    from app.models import PmProject
    from app.services import monitoring_rules as rules

    project = PmProject(project_no="internal", pr_no="PR-10", po_no="PO-20", stage=rules.STAGE2)
    project.linked_at_no = "AT-30"
    assert project.business_no == "PR-10"
    project.stage = rules.ONGOING
    assert project.business_no == "PO-20"
    project.po_no = None
    assert project.business_no == "AT-30"
    project.linked_at_no = None
    assert project.business_no == ""

def test_registration_saves_and_preserves_contract_type(admin):
    dept, spoc_dept, spoc = setup(admin)
    body = reg_body(dept, spoc_dept, spoc, contract_type="BOO")
    created = post(admin, B + "/projects", body)
    pid = created["project_id"]
    assert created["contract_type"] == "BOO"
    assert admin.get(B + "/projects/" + pid).json()["data"]["contract_type"] == "BOO"
    changed = admin.put(B + "/projects/" + pid, json={**body, "contract_type":"COM"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["contract_type"] == "COM"
    unchanged = {key: value for key, value in body.items() if key != "contract_type"}
    assert admin.put(B + "/projects/" + pid, json=unchanged).status_code == 200
    assert admin.get(B + "/projects/" + pid).json()["data"]["contract_type"] == "COM"
