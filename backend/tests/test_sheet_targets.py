from datetime import date

from sqlalchemy import select

from app.models import AppraisalPeriod, EmployeeKpaPlan, KpaDefinition, MonthlyPerformance
from test_foundation import employee
from test_kpa_library import entry
from test_performance import employee_login, post


def fy_cycle(admin):
    today = date.today()
    year = today.year if today.month >= 4 else today.year - 1
    return post(admin, "/api/v1/appraisal-cycles",
                {"name": f"FY {year}-{str(year + 1)[2:]}", "start_date": f"{year}-04-01", "end_date": f"{year + 1}-03-31"})


def test_sheet_targets_reach_employee_monthly_rows(admin, db):
    cycle = fy_cycle(admin)
    assert admin.post("/api/v1/performance/library", json=entry()).status_code == 200
    e = post(admin, "/api/v1/employees", employee("SHT001"))
    token = admin.headers["Authorization"]
    employee_login(admin, e)
    mine = admin.get("/api/v1/performance/targets/role/my", params={"cycle_id": cycle["id"]})
    assert mine.status_code == 200 and mine.json()["data"]["employee"]["roles"] == ["Employee"], mine.text
    admin.headers["Authorization"] = token
    plan = db.scalar(select(EmployeeKpaPlan).where(EmployeeKpaPlan.employee_id == e["id"]))
    assert plan is not None
    kpa = db.scalar(select(KpaDefinition).where(KpaDefinition.code == "DARP001"))
    months = [float(i + 1) for i in range(12)]
    r = admin.put("/api/v1/performance/targets/sheet", json={"cycle_id": cycle["id"], "items": [
        {"kpa_id": kpa.id, "months": months, "annual": 78, "remarks": ""}]})
    assert r.status_code == 200, r.text
    db.expire_all()
    rows = {p.start_date.month: m.target for m, p in db.execute(
        select(MonthlyPerformance, AppraisalPeriod).join(AppraisalPeriod, MonthlyPerformance.period_id == AppraisalPeriod.id)
        .where(MonthlyPerformance.plan_id == plan.id))}
    assert rows.get(4) == "1" and rows.get(3) == "12", rows

    # A manually changed month is kept; months still holding the old sheet value follow the new sheet.
    april = db.scalar(select(MonthlyPerformance).join(AppraisalPeriod, MonthlyPerformance.period_id == AppraisalPeriod.id)
                      .where(MonthlyPerformance.plan_id == plan.id, AppraisalPeriod.start_date == date.fromisoformat(cycle["start_date"])))
    april.target = "99"
    db.commit()
    r = admin.put("/api/v1/performance/targets/sheet", json={"cycle_id": cycle["id"], "items": [
        {"kpa_id": kpa.id, "months": [v * 2 for v in months], "annual": 156, "remarks": ""}]})
    assert r.status_code == 200, r.text
    db.expire_all()
    rows = {p.start_date.month: m.target for m, p in db.execute(
        select(MonthlyPerformance, AppraisalPeriod).join(AppraisalPeriod, MonthlyPerformance.period_id == AppraisalPeriod.id)
        .where(MonthlyPerformance.plan_id == plan.id))}
    assert rows[4] == "99" and rows[5] == "4" and rows[3] == "24", rows


def test_ended_empty_lines_hidden_from_annual_review(admin, db):
    from datetime import timedelta
    from app.models import EmployeeBusinessRole
    cycle = fy_cycle(admin)
    assert admin.post("/api/v1/performance/library", json=entry()).status_code == 200
    e = post(admin, "/api/v1/employees", employee("SHT002"))
    token = admin.headers["Authorization"]
    employee_login(admin, e)
    admin.headers["Authorization"] = token
    plan = db.scalar(select(EmployeeKpaPlan).where(EmployeeKpaPlan.employee_id == e["id"]))
    old = db.get(EmployeeBusinessRole, plan.assignment_id)
    # A leftover line from a role correction: started and ended yesterday, nothing reported.
    day = date.today() - timedelta(days=1)
    stale = EmployeeBusinessRole(organization_id=old.organization_id, employee_id=e["id"], role_id=old.role_id,
                                 effective_from=day, effective_to=day, created_by=old.created_by, updated_by=old.created_by)
    db.add(stale)
    db.flush()
    fields = {c.name: getattr(plan, c.name) for c in EmployeeKpaPlan.__table__.columns
              if c.name not in ("id", "assignment_id", "effective_from", "effective_to", "created_at", "updated_at")}
    db.add(EmployeeKpaPlan(**{**fields, "assignment_id": stale.id, "effective_from": day, "effective_to": day}))
    db.commit()
    summary = admin.get("/api/v1/performance/workflow/review-summary",
                        params={"employee_id": e["id"], "cycle_id": cycle["id"], "review_type": "Annual"})
    assert summary.status_code == 200, summary.text
    assert [k["kpa_code"] for k in summary.json()["data"]["kpas"]] == ["DARP001"]
