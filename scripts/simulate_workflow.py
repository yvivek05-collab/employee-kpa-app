"""End-to-end rehearsal of the KPA process through the API, exactly as the screens call it.

Builds a small Projects Department, runs a financial year up to the current month, then checks
calculations, role-based access, evidence and the three dashboards against values computed here.

Run ONLY against an empty rehearsal database (the script refuses if employees already exist):

    $env:SIM_ADMIN_EMAIL = "rehearsal-admin@example.org"
    $env:SIM_ADMIN_PASSWORD = "<that admin's password>"
    python scripts/simulate_workflow.py --base-url http://127.0.0.1:8021 --origin http://localhost:5176

Exit code 0 means every check passed; each failure is printed with what was expected.
"""
import argparse
import os
import sys
from datetime import date

import httpx

API = "/api/v1"
FLOW = API + "/performance/workflow"
PDF = b"%PDF-1.4\n% KPA rehearsal evidence\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"

# Monthly actuals from April; the targets are fixed for every month.
TARGETS = {"PE01": "10", "PE02": "4", "PM01": "95"}
ACTUALS = {
    ("P1003", "PE01"): [10, 12, 9, 10, 7, 11, 10, 8, 9, 11, 10, 12],
    ("P1003", "PE02"): [4, 4, 3, 4, 4, 5, 4, 4, 4, 4, 3, 4],
    ("P1004", "PE01"): [8, 9, 10, 10, 10, 10, 11, 12, 10, 9, 10, 11],
    ("P1004", "PE02"): [4, 3, 4, 4, 2, 4, 4, 5, 4, 4, 4, 4],
    ("P1002", "PM01"): [96, 94, 97, 95, 90, 98, 99, 96, 95, 97, 96, 98],
    ("P1001", "PM01"): [95, 95, 96, 94, 93, 97, 98, 99, 95, 96, 97, 98],
    ("P2001", "PE01"): [5, 6, 7, 6, 5, 8, 7, 6, 7, 8, 7, 9],
    ("P2001", "PE02"): [2, 3, 2, 3, 2, 3, 3, 2, 3, 2, 3, 3],
}
PEOPLE = [
    # number, name, department, designation, KPA role, review role, reports to
    ("P1001", "Arun Mishra", "PROJECTS", "GM", "Project Lead", "Department Head", None),
    ("P1002", "Sunita Patel", "PROJECTS", "AGM", "Project Lead", "Reporting Officer", "P1001"),
    ("P1003", "Rahul Das", "PROJECTS", "MGR", "Project Engineer", None, "P1002"),
    ("P1004", "Priya Nayak", "PROJECTS", "MGR", "Project Engineer", None, "P1002"),
    ("P2001", "Vikram Rao", "PLATE MILL", "MGR", "Project Engineer", None, "P1001"),
]
KPAS = [
    ("PE01", "Project milestones completed", "NOS", "Project Engineer", True),
    ("PE02", "Site safety inspections conducted", "NOS", "Project Engineer", False),
    ("PM01", "Project schedule adherence", "PERCENT", "Project Lead", True),
]
SCOPES = {"Reporting Officer": "reports", "Department Head": "department"}


class Run:
    def __init__(self, base, origin):
        self.base, self.origin = base, origin
        self.failures, self.checks = [], 0

    def client(self):
        return httpx.Client(base_url=self.base, headers={"Origin": self.origin}, timeout=60)

    def check(self, condition, label, detail=""):
        self.checks += 1
        if condition:
            print(f"  ok   {label}")
        else:
            self.failures.append(f"{label}: {detail}")
            print(f"  FAIL {label}: {detail}")


def call(client, method, path, expect=(200, 201), **kwargs):
    response = client.request(method, path, **kwargs)
    if response.status_code not in expect:
        raise SystemExit(f"{method} {path} -> {response.status_code}: {response.text[:400]}")
    return response.json().get("data") if "json" in response.headers.get("content-type", "") else response


def sign_in(client, identifier, password):
    token = call(client, "POST", API + "/auth/login", json={"identifier": identifier, "password": password})["access_token"]
    client.headers["Authorization"] = "Bearer " + token


def everything(client, path, **params):
    rows, page = [], 1
    while True:
        result = call(client, "GET", path, params={**params, "page": page, "page_size": 100})
        rows += result["items"]
        if len(rows) >= result["total"] or not result["items"]:
            return rows
        page += 1


def achievement(actual, target):
    return float(actual) / float(target) * 100


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--origin", required=True)
    args = parser.parse_args()
    email, password = os.environ.get("SIM_ADMIN_EMAIL"), os.environ.get("SIM_ADMIN_PASSWORD")
    if not email or not password:
        raise SystemExit("Set SIM_ADMIN_EMAIL and SIM_ADMIN_PASSWORD")
    run = Run(args.base_url, args.origin)
    admin = run.client()
    sign_in(admin, email, password)
    if call(admin, "GET", API + "/employees", params={"page_size": 1})["total"]:
        raise SystemExit("This database already has employees. Use an empty rehearsal database.")
    today = date.today()

    print("1. Organisation masters and financial year")
    plant = call(admin, "POST", API + "/organization-nodes", json={"kind": "plant", "code": "RSP", "name": "Rourkela Steel Plant"})
    call(admin, "POST", f"{API}/organization-nodes/{plant['id']}/standard-departments")
    departments = {d["name"]: d for d in everything(admin, API + "/organization-nodes", kind="department")}
    designations = {code: call(admin, "POST", API + "/organization-nodes", json={"kind": "designation", "code": code, "name": name})
                    for code, name in [("GM", "General Manager"), ("AGM", "Asst. General Manager"), ("MGR", "Manager")]}
    year = today.year if today.month >= 4 else today.year - 1
    start, end = date(year, 4, 1), date(year + 1, 3, 31)
    cycle = call(admin, "POST", API + "/appraisal-cycles", json={"name": f"FY {year}-{str(year + 1)[-2:]}", "start_date": str(start), "end_date": str(end)})
    cycle = call(admin, "PUT", f"{API}/appraisal-cycles/{cycle['id']}", json={"name": cycle["name"], "start_date": str(start), "end_date": str(end), "status": "Open", "version": cycle["version"]})
    periods = next(c for c in call(admin, "GET", API + "/performance/cycles") if c["id"] == cycle["id"])["periods"]
    run.check(len(periods) == 12, "financial year has 12 monthly periods", len(periods))
    open_months = [p for p in periods if date.fromisoformat(p["start_date"]) <= today]
    current = open_months[-1]

    print("2. Employees")
    staff = {}
    for number, name, department, designation, *_ in PEOPLE:
        staff[number] = call(admin, "POST", API + "/employees", json={
            "employee_number": number, "full_name": name, "status": "Active",
            "department_id": departments[department]["id"], "designation_id": designations[designation]["id"]})
    listed = {e["employee_number"]: e for e in everything(admin, API + "/employees")}
    run.check(listed["P1003"]["department_name"] == "PROJECTS" and listed["P1003"]["designation_name"] == "Manager",
              "employee list shows department and designation", listed["P1003"])

    print("3. Organisation structure, published")
    level = call(admin, "POST", API + "/performance/structures/levels", json={"code": "DEPT", "name": "Department", "level_order": 2})
    chart = call(admin, "POST", API + "/performance/structures", json={"effective_from": str(start), "reason": "Projects Department structure", "head_employee_id": staff["P1001"]["id"]})
    url = f"{API}/performance/structures/{chart['id']}"
    version = call(admin, "GET", url)["structure"]["version"]
    # Node code is free text; the department is matched by name.
    call(admin, "POST", url + "/nodes", json={"code": "PRJ", "name": "Projects", "type_id": level["id"], "head_id": staff["P1001"]["id"],
                                              "effective_from": str(start), "version": version, "reason": "Projects department unit"})
    hierarchy = call(admin, "GET", url + "/hierarchy")
    people = [{"employee_id": staff[n]["id"], "manager_id": staff[m]["id"] if m else None, "position": d,
               "department_id": staff[n]["department_id"], "designation_id": staff[n]["designation_id"]}
              for n, _, _, d, _, _, m in PEOPLE]
    call(admin, "PUT", url + "/hierarchy", json={"version": hierarchy["version"], "reason": "Reporting lines", "people": people})
    for action in ("submit", "approve", "publish"):
        version = call(admin, "GET", url)["structure"]["version"]
        call(admin, "POST", f"{url}/actions/{action}", json={"version": version, "reason": f"Structure {action}"})
    run.check(call(admin, "GET", url)["structure"]["status"] == "Published", "structure published")

    print("4. Roles, KPAs and access")
    roles = {name: call(admin, "POST", FLOW + "/security/roles", json={"name": name}) for name in ("Project Engineer", "Project Lead")}
    for code, name, unit, role, evidence in KPAS:
        call(admin, "POST", API + "/performance/library", json={"DARPAN_DEPT_CODE": "PRJ", "DARPAN_DEPT_NAME": "Projects", "KPA_CODE": code,
                                                               "KPA_NAME": name, "KPA_UNIT": unit, "Role": role, "evidence_required": evidence})
    built_in = {r["name"]: r for r in call(admin, "GET", FLOW + "/security")["roles"]}
    accounts = {}
    for number, _, _, _, kpa_role, review_role, _ in PEOPLE:
        accounts[number] = call(admin, "POST", API + "/accounts", json={"employee_id": staff[number]["id"], "role_id": roles[kpa_role]["id"], "scope": "self"})
        if review_role:
            call(admin, "POST", f"{FLOW}/security/accounts/{accounts[number]['id']}/grant", json={"role_id": built_in[review_role]["id"], "scope": SCOPES[review_role]})
    plans = {(p["employee_number"], p["kpa_code"]): p for p in everything(admin, API + "/performance/plans")}
    run.check(set(plans) == set(ACTUALS), "every employee received exactly their role's KPAs", sorted(set(plans) ^ set(ACTUALS)))
    run.check(all(p["effective_from"] == str(start) for p in plans.values()), "KPA plans cover the whole financial year",
              {k: p["effective_from"] for k, p in plans.items() if p["effective_from"] != str(start)})

    print("5. Annual targets, monthly breakdown")
    for (number, code), plan in plans.items():
        for period in periods:
            call(admin, "POST", API + "/performance/targets", json={"plan_id": plan["id"], "period_id": period["id"], "value": TARGETS[code], "reason": "Annual target plan"})
    monthly = everything(admin, FLOW + "/monthly", cycle_id=cycle["id"])
    run.check(len(monthly) == len(plans) * 12, "12 monthly targets per KPA", f"{len(monthly)} of {len(plans) * 12}")

    def record(client, number, code, period):
        return next(r for r in everything(client, FLOW + "/monthly", cycle_id=cycle["id"], period_id=period["id"])
                    if r["plan_id"] == plans[(number, code)]["id"])

    def upload(client, row, correction=False):
        return call(client, "POST", f"{API}/performance/monthly/{row['id']}/evidence", content=PDF,
                    params={"title": "Monthly proof", "filename": f"{row['kpa_code']}-{row['month'][:7]}.pdf",
                            "evidence_date": row["month"], "correction": correction})

    print(f"6. History backfilled by admin ({len(open_months) - 1} past months), approved")
    for index, period in enumerate(open_months[:-1]):
        for (number, code), values in ACTUALS.items():
            row = record(admin, number, code, period)
            saved = call(admin, "POST", API + "/performance/actuals", json={"plan_id": row["plan_id"], "period_id": period["id"],
                                                                           "value": str(values[index]), "reason": "Historical backfill", "version": row["version"]})
            if plans[(number, code)]["evidence_required"]:
                upload(admin, row, correction=True)
            submitted = call(admin, "POST", f"{FLOW}/monthly/{row['id']}/action", json={"action": "submit", "version": saved["version"]})
            for file in call(admin, "GET", f"{FLOW}/monthly/{row['id']}/evidence"):
                if file["current"]:
                    call(admin, "POST", f"{FLOW}/evidence/{file['id']}/verify", json={"status": "Verified"})
            call(admin, "POST", f"{FLOW}/monthly/{row['id']}/action", json={"action": "approve", "version": submitted["version"]})

    print(f"7. {current['start_date'][:7]}: employees sign in, update, attach evidence")
    me = {}
    for number, *_ in PEOPLE:
        client = run.client()
        sign_in(client, number, number)
        blocked = client.get(FLOW + "/my-plans", params={"cycle_id": cycle["id"]})
        run.check(blocked.status_code == 403, f"{number} must change the default password first", blocked.status_code)
        new_password = f"Rsp!{number}Kpa26"
        call(client, "POST", API + "/auth/change-password", json={"current_password": number, "password": new_password})
        sign_in(client, number, new_password)
        me[number] = client
    index = len(open_months) - 1
    for (number, code), values in ACTUALS.items():
        client = me[number]
        row = next(r for r in everything(client, FLOW + "/my-monthly", cycle_id=cycle["id"]) if r["plan_id"] == plans[(number, code)]["id"] and r["period_id"] == current["id"])
        run.check(row["target"] == TARGETS[code] and row["can_edit_actual"], f"{number} {code} sees target and may edit", row.get("target"))
        entry = {"plan_id": row["plan_id"], "period_id": current["id"], "value": str(values[index]), "reason": "Monthly actual"}
        draft = call(client, "POST", API + "/performance/actuals", json={**entry, "version": row["version"]})
        if number == "P2001":
            continue  # left as a draft: shows as pending on the dashboards
        if plans[(number, code)]["evidence_required"]:
            refused = client.post(FLOW + "/monthly/save", json={"rows": [{**entry, "version": draft["version"]}]})
            run.check(refused.status_code == 422, f"{number} {code} cannot submit without required evidence", refused.status_code)
            upload(client, row)
        call(client, "POST", FLOW + "/monthly/save", json={"rows": [{**entry, "version": draft["version"]}]})

    print("8. Reviews: Reporting Officer and Head of Department")
    officer, head = me["P1002"], me["P1001"]
    queue = {r["employee_number"] for r in everything(officer, FLOW + "/monthly", mode="reviews")}
    run.check(queue == {"P1003", "P1004"}, "Reporting Officer's queue holds only direct reports", sorted(queue))
    queue = {r["employee_number"] for r in everything(head, FLOW + "/monthly", mode="reviews")}
    run.check(queue == {"P1002", "P1003", "P1004"}, "HOD's queue holds own department only", sorted(queue))
    own = record(me["P1003"], "P1003", "PE01", current)
    refused = me["P1003"].post(f"{FLOW}/monthly/{own['id']}/action", json={"action": "approve", "version": own["version"]})
    run.check(refused.status_code == 403, "employee cannot approve own record", refused.status_code)

    def approve(reviewer, number, code):
        row = record(reviewer, number, code, current)
        for file in call(reviewer, "GET", f"{FLOW}/monthly/{row['id']}/evidence"):
            if file["current"] and file["review_status"] != "Verified":
                call(reviewer, "POST", f"{FLOW}/evidence/{file['id']}/verify", json={"status": "Verified"})
        row = record(reviewer, number, code, current)
        return call(reviewer, "POST", f"{FLOW}/monthly/{row['id']}/action", json={"action": "approve", "version": row["version"]})

    # Priya's milestone figure is returned once for correction, then approved.
    row = record(officer, "P1004", "PE01", current)
    call(officer, "POST", f"{FLOW}/monthly/{row['id']}/action", json={"action": "return", "version": row["version"], "remarks": "Attach milestone sign-off sheet"})
    row = record(me["P1004"], "P1004", "PE01", current)
    run.check(row["status"] == "Returned", "returned record reaches the employee", row["status"])
    upload(me["P1004"], row)
    call(me["P1004"], "POST", FLOW + "/monthly/save", json={"rows": [{"plan_id": row["plan_id"], "period_id": current["id"], "value": row["actual"],
                                                                      "reason": "Corrected with sign-off", "version": record(me["P1004"], "P1004", "PE01", current)["version"]}]})
    run.check(record(officer, "P1004", "PE01", current)["status"] == "Resubmitted", "corrected record is resubmitted", "")
    for number, code in [("P1003", "PE01"), ("P1003", "PE02"), ("P1004", "PE01"), ("P1004", "PE02")]:
        approve(officer, number, code)
    approve(head, "P1002", "PM01")
    approve(admin, "P1001", "PM01")

    print("9. Role-based access")
    rahul = me["P1003"]
    run.check(rahul.get(API + "/employees").status_code == 403, "employee cannot open the employee master", "")
    run.check(rahul.get(FLOW + "/admin/dashboard").status_code == 403, "employee cannot open the admin dashboard", "")
    seen = {r["employee_number"] for r in everything(rahul, FLOW + "/monthly", cycle_id=cycle["id"])}
    run.check(seen == {"P1003"}, "employee sees only own monthly records", sorted(seen))
    other = record(admin, "P1004", "PE01", current)
    files = call(admin, "GET", f"{FLOW}/monthly/{other['id']}/evidence")
    run.check(rahul.get(f"{FLOW}/evidence/{files[0]['id']}/download").status_code == 404, "employee cannot download a colleague's evidence", "")
    seen = {r["employee_number"] for r in everything(officer, FLOW + "/monthly", cycle_id=cycle["id"])}
    run.check(seen == {"P1002", "P1003", "P1004"}, "Reporting Officer sees self and direct reports", sorted(seen))
    seen = {r["employee_number"] for r in everything(head, FLOW + "/monthly", cycle_id=cycle["id"])}
    run.check("P2001" not in seen and {"P1001", "P1002", "P1003", "P1004"} <= seen, "HOD sees own department, not other departments", sorted(seen))

    print("10. Calculations and dashboards")
    rows = everything(admin, FLOW + "/monthly", cycle_id=cycle["id"], period_id=current["id"])
    scored = [achievement(r["actual"], r["target"]) for r in rows if r["actual"] is not None]
    expected = round(sum(scored) / len(scored), 1)
    board = call(admin, "GET", FLOW + "/admin/dashboard", params={"cycle_id": cycle["id"], "period_id": current["id"]})
    run.check(board["achievement"] == expected, "admin overall achievement matches target vs actual", f"{board['achievement']} != {expected}")
    run.check(board["employees"] == 5 and board["kpas"] == len(KPAS), "admin employee and KPA counts", (board["employees"], board["kpas"]))
    bands = {"On Target": 0, "At Risk": 0, "Delayed": 0}
    for value in scored:
        bands["On Target" if value >= 100 else "At Risk" if value >= 80 else "Delayed"] += 1
    run.check(all(board["statuses"][k] == v for k, v in bands.items()), "admin status bands", (board["statuses"], bands))
    run.check(board["submitted"] == 4, "admin submitted-employee count (P2001 still draft)", board["submitted"])

    hod = call(head, "GET", FLOW + "/department-head/dashboard", params={"cycle_id": cycle["id"], "period_id": current["id"]})
    run.check(hod["configured"] and hod["department"]["name"] == "PROJECTS", "HOD dashboard linked to PROJECTS", hod.get("department"))
    dept = [r for r in rows if r["employee_number"] in {"P1001", "P1002", "P1003", "P1004"}]
    run.check(hod["employees"] == 4 and hod["submitted_employees"] == 4, "HOD headcount and submissions exclude other departments", (hod["employees"], hod["submitted_employees"]))
    run.check(hod["evidence_uploaded"] == sum(bool(r["evidence_count"]) for r in dept), "HOD evidence count", hod["evidence_uploaded"])
    trend = {t["month"]: t["achievement"] for t in hod["trend"]}
    first = [r for r in everything(admin, FLOW + "/monthly", cycle_id=cycle["id"], period_id=open_months[0]["id"]) if r["employee_number"] != "P2001"]
    expected_first = round(sum(achievement(r["actual"], r["target"]) for r in first) / len(first), 1)
    run.check(trend.get(open_months[0]["start_date"][:7]) == expected_first, "HOD monthly trend matches April data", (trend, expected_first))

    people = {f["name"]: f["achievement"] for f in hod["focus"]}
    rahul_now = [achievement(r["actual"], r["target"]) for r in dept if r["employee_number"] == "P1003"]
    run.check(set(people) == {"Arun Mishra", "Sunita Patel", "Rahul Das", "Priya Nayak"} and people["Rahul Das"] == round(sum(rahul_now) / len(rahul_now), 1),
              "HOD employee-wise achievement", people)

    mine = [r for r in everything(rahul, FLOW + "/my-monthly", cycle_id=cycle["id"]) if r["actual"] is not None]
    run.check(len(mine) == 2 * len(open_months) and all(r["status"] == "Approved" for r in mine), "employee's months are all approved", len(mine))
    total = sum(ACTUALS[("P1003", "PE01")][:len(open_months)])
    annual = next(r for r in everything(rahul, API + "/performance/annual") if r["kpa_code"] == "PE01")
    run.check(float(annual["annual_actual"]) == total and float(annual["annual_target"]) == 10 * 12,
              "annual total (Sum) and annual target", (annual["annual_actual"], annual["annual_target"], total))
    pm = next(r for r in everything(officer, API + "/performance/annual") if r["kpa_code"] == "PM01")
    values = ACTUALS[("P1002", "PM01")][:len(open_months)]
    run.check(abs(float(pm["annual_actual"]) - sum(values) / len(values)) < 1e-6, "percentage KPA uses Average", (pm["annual_actual"], sum(values) / len(values)))
    export = rahul.get(FLOW + "/annual-matrix/export", params={"cycle_id": cycle["id"], "employee_id": staff["P1003"]["id"]})
    run.check(export.status_code == 200 and export.content[:2] == b"PK", "employee downloads own annual matrix", export.status_code)
    for kind in ("reports", "project-reports"):
        for fmt, magic in (("xlsx", b"PK"), ("pdf", b"%PDF")):
            response = admin.get(f"{FLOW}/{kind}/export", params={"cycle_id": cycle["id"], "format": fmt})
            run.check(response.status_code == 200 and response.content.startswith(magic), f"{kind} {fmt} export", response.status_code)

    print(f"\n{run.checks - len(run.failures)} of {run.checks} checks passed")
    for failure in run.failures:
        print("  -", failure)
    sys.exit(1 if run.failures else 0)


if __name__ == "__main__":
    main()
