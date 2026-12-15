from datetime import date, timedelta
from sqlalchemy import select
from app.main import app
from app.models import User, PmScurvePlan, PmPlanActivity, PmSettings
from app.api.v1.monitoring import Access, access
from app.services import monitoring_rules as R
from test_performance import post


def test_dpr_viewer_can_create_and_edit_within_admin_window(admin, db):
    project = post(admin, "/api/v1/monitoring/projects/quick", {"name":"DPR permission project", "cost":10})
    user = db.scalar(select(User).where(User.email == "admin@example.org"))
    a = Access(db, user)
    a.admin = False
    a.all_projects = False
    a.planner_all = False
    a.mine = {project["id"]}
    a.role_mine = {project["id"]}
    a.codes = a.role_codes = {R.code("dpr", "view")}
    plan = PmScurvePlan(project_id=project["id"], fy=R.fy_of(a.today), version=1, name="Published", status="published", active=True)
    db.add(plan)
    db.flush()
    activity = PmPlanActivity(plan_id=plan.id, grp="Civil", name="Work", uom="Nos", scope_qty=100, weight=100, months=[0]*12)
    db.add(activity)
    db.commit()
    app.dependency_overrides[access] = lambda: a
    try:
        path = f"/api/v1/monitoring/projects/{project['id']}/dpr"
        on = (a.today - timedelta(days=3)).isoformat()
        payload = {"on":on, "remarks":"", "actuals":[{"activity_id":activity.id,"qty":2,"details":"Work area"}], "manpower":[{"contractor":"Agency", "count":5}]}
        before = admin.get(path, params={"on":on})
        assert before.status_code == 200, before.text
        assert before.json()["data"]["canEdit"] is True
        saved = admin.put(path, json=payload)
        assert saved.status_code == 200, saved.text
        payload["actuals"][0]["qty"] = 3
        payload["manpower"][0]["count"] = 6
        edited = admin.put(path, json=payload)
        assert edited.status_code == 200, edited.text
        assert edited.json()["data"]["entry"]["manpower"][0]["count"] == 6
        old = (a.today - timedelta(days=4)).isoformat()
        assert admin.get(path, params={"on":old}).json()["data"]["canEdit"] is False
        assert admin.put(path, json={**payload, "on":old}).status_code == 403
        settings = db.get(PmSettings, user.organization_id)
        settings.dpr_backdate_days = 5
        db.commit()
        assert admin.put(path, json={**payload, "on":old}).status_code == 200
        assert admin.put(path, json={**payload, "on":(a.today + timedelta(days=1)).isoformat()}).status_code == 422
    finally:
        app.dependency_overrides.pop(access, None)
