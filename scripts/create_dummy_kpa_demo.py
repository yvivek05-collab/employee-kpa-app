"""Create two isolated demo accounts and ten role-assigned KPAs in the local review app."""

import json
import secrets
import sys
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.main import app  # noqa: E402


KPAS = [
    ("DEMO_KPA_01", "Complete monthly work orders", "NOS", 1),
    ("DEMO_KPA_02", "Close safety observations", "NOS", 1),
    ("DEMO_KPA_03", "Submit inspection reports", "NOS", 1),
    ("DEMO_KPA_04", "Resolve equipment defects", "NOS", 1),
    ("DEMO_KPA_05", "Complete planned maintenance", "PERCENT", 1),
    ("DEMO_KPA_06", "Process service requests", "NOS", 2),
    ("DEMO_KPA_07", "Close customer complaints", "NOS", 2),
    ("DEMO_KPA_08", "Complete quality checks", "NOS", 2),
    ("DEMO_KPA_09", "Submit progress reports", "NOS", 2),
    ("DEMO_KPA_10", "Meet delivery schedule", "PERCENT", 2),
]


def data(response):
    if response.status_code not in (200, 201):
        raise RuntimeError(f"{response.request.method} {response.request.url}: {response.status_code} {response.text}")
    return response.json()["data"]


def main():
    access = ROOT / ".local-access.txt"
    if not access.exists():
        raise SystemExit("Local review credentials are missing (.local-access.txt).")
    credentials = dict(line.split(": ", 1) for line in access.read_text().splitlines() if ": " in line)
    secrets_file = ROOT / ".local-demo-access.json"
    existing = json.loads(secrets_file.read_text()) if secrets_file.exists() else {}
    passwords = {str(n): existing.get(str(n), secrets.token_urlsafe(20) + "!aA1") for n in (1, 2)}
    with TestClient(app, base_url="http://localhost:5173") as client:
        client.headers["Origin"] = "http://localhost:5173"
        token = data(client.post("/api/v1/auth/login", json={"identifier": credentials["Username"], "password": credentials["Password"]}))["access_token"]
        client.headers["Authorization"] = "Bearer " + token
        security = data(client.get("/api/v1/performance/workflow/security"))
        roles = {row["name"]: row for row in security["roles"]}
        employees = {}
        for n in (1, 2):
            role_name = f"Demo User {n} KPA"
            role = roles.get(role_name) or data(client.post("/api/v1/performance/workflow/security/roles", json={"name": role_name}))
            number = f"DEMO_USER_{n}"
            found = data(client.get("/api/v1/employees", params={"search": number}))
            employee = next((row for row in found["items"] if row["employee_number"] == number), None)
            if employee is None:
                employee = data(client.post("/api/v1/employees", json={
                    "employee_number": number, "full_name": f"Demo User {n}",
                    "email": f"demo.user{n}@example.org", "date_of_joining": "2025-01-01",
                    "effective_from": "2025-01-01", "reason": "KPA demonstration",
                }))
            employees[n] = employee
            account = next((row for row in security["accounts"] if row["employee_id"] == employee["id"]), None)
            if account is None:
                data(client.post("/api/v1/accounts", json={"employee_id": employee["id"], "password": passwords[str(n)], "role_id": role["id"], "scope": "self"}))
            elif not any(grant["role_id"] == role["id"] for grant in account["grants"]):
                data(client.post(f"/api/v1/performance/workflow/security/accounts/{account['id']}/grant", json={"role_id": role["id"], "scope": "self"}))
        library = {row["KPA_CODE"]: row for row in data(client.get("/api/v1/performance/library"))}
        for code, name, unit, n in KPAS:
            if code not in library:
                data(client.post("/api/v1/performance/library", json={"DARPAN_DEPT_CODE": "DEMO", "DARPAN_DEPT_NAME": "Demonstration", "KPA_CODE": code, "KPA_NAME": name, "KPA_UNIT": unit, "Role": f"Demo User {n} KPA"}))
            elif f"Demo User {n} KPA" not in library[code]["roles"]:
                raise RuntimeError(f"{code} already exists with a different role")
        today = date.today()
        cycles = data(client.get("/api/v1/appraisal-cycles", params={"page_size": 100}))
        cycle = next((row for row in cycles["items"] if row["start_date"] <= today.isoformat() <= row["end_date"]), None)
        if cycle is None:
            cycle = data(client.post("/api/v1/appraisal-cycles", json={"name": "Demo KPA 2026", "start_date": "2026-01-01", "end_date": "2026-12-31"}))
        print(f"Cycle: {cycle['name']}")
        for n in (1, 2):
            plans = data(client.get("/api/v1/performance/plans", params={"employee_id": employees[n]["id"], "cycle_id": cycle["id"], "page_size": 100}))
            demo = [row for row in plans["items"] if row["kpa_code"].startswith("DEMO_KPA_")]
            print(f"User {n} ({employees[n]['employee_number']}): {len(demo)} KPAs: " + ", ".join(row["kpa_code"] for row in demo))
            if len(demo) != 5:
                raise RuntimeError(f"Expected five KPAs for User {n}, found {len(demo)}")
        for n in (1, 2):
            personal_token = data(client.post("/api/v1/auth/login", json={"identifier": employees[n]["employee_number"], "password": passwords[str(n)]}))["access_token"]
            client.headers["Authorization"] = "Bearer " + personal_token
            own = data(client.get("/api/v1/performance/plans", params={"cycle_id": cycle["id"], "page_size": 100}))
            demo_codes = {row["kpa_code"] for row in own["items"] if row["kpa_code"].startswith("DEMO_KPA_")}
            expected = {code for code, _, _, owner in KPAS if owner == n}
            if demo_codes != expected:
                raise RuntimeError(f"User {n} personal view mismatch: {sorted(demo_codes)}")
    secrets_file.write_text(json.dumps(passwords, indent=2))
    print("Credentials saved in .local-demo-access.json")


if __name__ == "__main__":
    main()
