from datetime import date
from test_foundation import employee
from test_performance import post
from app.models import Project, PmProject

def test_plant_amr_quick_project_persists_all_fields(admin, db):
    plant = post(admin, "/api/v1/organization-nodes", {"kind":"plant","code":"QA", "name":"Plant QA"})
    dept = post(admin, "/api/v1/organization-nodes", {"kind":"department","code":"QD","name":"Dept QA","parent_id":plant["id"]})
    payload = {"plant_level":True,"name":"Plant AMR persistence","department_id":dept["id"],"at_no":"AT-45",
               "at_date":"2025-01-03","party":"Example Agency","start":"2025-01-31",
               "implementation_period":2,"implementation_unit":"Month","anticipated_finish":"2025-05-01",
               "actual_completion_date":"2025-05-02"}
    created = post(admin, "/api/v1/monitoring/projects/quick", payload)
    db.expire_all()
    p, m = db.get(Project,created["id"]), db.get(PmProject,created["id"])
    assert (p.department_id,p.loa_date,p.contractor,p.start_date,p.planned_completion_date)==(dept["id"],date(2025,1,3),"Example Agency",date(2025,1,31),date(2025,3,31))
    assert (p.schedule_count,p.schedule_unit,m.po_no,m.expected_finish,p.actual_completion_date)==(2,"Month","AT-45",date(2025,5,1),date(2025,5,2))
    master = admin.get('/api/v1/monitoring/amr/plant').json()['data']['rows']
    plant_row = next(row for row in master if row['id'] == p.id)
    assert plant_row['executing_agency'] == 'Example Agency'
    assert plant_row['at_no'] == 'AT-45'
    from app.models import PmPlantAmr
    admin.put('/api/v1/monitoring/amr/plant/' + p.id, json={'scheme_no':'existing', 'executing_agency':'Example Agency', 'remarks':''})
    edited = admin.put('/api/v1/monitoring/amr/plant/' + p.id, json={'executing_agency':'Updated Agency', 'remarks':''})
    assert edited.status_code == 200, edited.text
    db.expire_all()
    assert db.get(Project, p.id).contractor == 'Updated Agency'
    assert db.get(PmPlantAmr, p.id).scheme_no == 'existing'
    assert next(row for row in edited.json()['data']['rows'] if row['id'] == p.id)['executing_agency'] == 'Updated Agency'
    duplicate_name = admin.post("/api/v1/monitoring/projects/quick", json={**payload, "name":"  PLANT AMR PERSISTENCE  ", "at_no":"OTHER"})
    assert duplicate_name.status_code == 409
    duplicate_at = admin.post("/api/v1/monitoring/projects/quick", json={**payload, "name":"Another project", "at_no":" at-45 "})
    assert duplicate_at.status_code == 409
    loaded = admin.get("/api/v1/monitoring/projects/" + p.id).json()["data"]
    assert loaded["stageName"] == "Completed"
    assert loaded["completedOn"] == "2025-05-02"


def test_plant_master_excludes_pre_execution_but_keeps_ongoing_and_completed(admin, db):
    plant = post(admin, "/api/v1/organization-nodes", {"kind":"plant", "code":"QF", "name":"Filter Plant"})
    dept = post(admin, "/api/v1/organization-nodes", {"kind":"department", "code":"QFD", "name":"Filter Dept", "parent_id":plant["id"]})
    payload = {"plant_level": True, "name": "Plant master stage filter", "at_no": "FILTER-1",
               "department_id": dept["id"], "start": "2025-01-01", "implementation_period": 12}
    created = post(admin, "/api/v1/monitoring/projects/quick", payload)
    project_id = created["id"]
    pm = db.get(PmProject, project_id)
    for stage, visible in ((4, False), (5, True), (6, True)):
        pm.stage = stage
        db.commit()
        response = admin.get("/api/v1/monitoring/amr/plant")
        assert response.status_code == 200, response.text
        assert (project_id in [row["id"] for row in response.json()["data"]["rows"]]) is visible
        assert project_id in [row["id"] for row in admin.get("/api/v1/monitoring/projects").json()["data"]]
    assert db.get(Project, project_id) is not None


def test_plant_master_re_appears_only_after_capex_plan_is_effective(admin, db):
    plant = post(admin, "/api/v1/organization-nodes", {"kind":"plant", "code":"REPL", "name":"RE Plant"})
    dept = post(admin, "/api/v1/organization-nodes", {"kind":"department", "code":"REDP", "name":"RE Dept", "parent_id":plant["id"]})
    created = post(admin, "/api/v1/monitoring/projects/quick", {"plant_level":True, "name":"RE plan project", "department_id":dept["id"], "start":"2025-01-01", "implementation_period":12})
    before = admin.get('/api/v1/monitoring/amr/plant').json()['data']
    assert before['showRe'] is False
    payload = post(admin, '/api/v1/monitoring/capex/plans', {'fy':before['fy'], 'plan_type':'RE', 'copy_from':'projects'})
    plan_id = payload['plan']['id']
    assert admin.get('/api/v1/monitoring/amr/plant').json()['data']['showRe'] is False
    assert admin.post(f'/api/v1/monitoring/capex/plans/{plan_id}/approve').status_code == 200
    assert admin.post(f'/api/v1/monitoring/capex/plans/{plan_id}/effective').status_code == 200
    after = admin.get('/api/v1/monitoring/amr/plant').json()['data']
    assert after['showRe'] is True
    assert next(r for r in after['rows'] if r['id'] == created['id'])['rePlanned'] is True


def test_plant_project_details_edit_updates_master_and_rejects_duplicate_at(admin, db):
    path = "/api/v1/monitoring/projects"
    plant = post(admin, "/api/v1/organization-nodes", {"kind":"plant", "code":"EDITPL", "name":"Edit Plant"})
    dept = post(admin, "/api/v1/organization-nodes", {"kind":"department", "code":"EDITDP", "name":"Edit Dept", "parent_id":plant["id"]})
    base = {"plant_level":True, "department_id":dept["id"], "start":"2025-01-01", "implementation_period":12}
    first = post(admin, path + "/quick", {**base, "name":"First edit project", "at_no":"EDIT-1"})
    second = post(admin, path + "/quick", {**base, "name":"Second edit project", "at_no":"EDIT-2"})
    admin.put('/api/v1/monitoring/amr/plant/' + first['id'], json={'scheme_no':'preserve', 'executing_agency':'Old', 'remarks':'keep'})
    first = admin.get(path + "/" + first["id"]).json()["data"]
    data = {"name":first["name"], "version":first["version"], "at_no":"EDIT-NEW", "at_date":"2025-02-01", "executing_agency":"New Agency", "implementation_period":18, "implementation_unit":"Month"}
    response = admin.put(path + '/' + first['id'], json=data)
    assert response.status_code == 200, response.text
    result = response.json()['data']
    assert (result['atNo'], result['executingAgency'], result['implementationPeriod']) == ('EDIT-NEW', 'New Agency', 18)
    row = next(r for r in admin.get('/api/v1/monitoring/amr/plant').json()['data']['rows'] if r['id'] == first['id'])
    assert (row['at_no'], row['executing_agency'], row['scheme_no'], row['remarks']) == ('EDIT-NEW', 'New Agency', 'preserve', 'keep')
    duplicate = admin.put(path + '/' + first['id'], json={**data, 'version':result['version'], 'at_no':'EDIT-2'})
    assert duplicate.status_code == 409

def test_new_capex_plan_seeds_requested_projects_with_zero_months(monkeypatch):
    from types import SimpleNamespace
    from app.api.v1 import monitoring_capex as capex
    from app.services import monitoring_rules as rules

    class FakeDb:
        def __init__(self):
            self.rows = []
        def add(self, row):
            self.rows.append(row)
        def flush(self):
            for index, row in enumerate(self.rows):
                if not row.id:
                    row.id = str(index + 1)

    def project(pid, category, stage, contract=None, completed=False, dropped=False):
        p = SimpleNamespace(id=pid, name=pid, contract_type=contract, actual_completion_date='2026-01-01' if completed else None)
        m = SimpleNamespace(stage=stage, dropped=dropped, po_no=None)
        return p, m, {'code':pid, 'category':category}

    items = [project('corporate', 'Corporate AMR', rules.ONGOING),
             project('completed-corporate', 'Corporate AMR', rules.COMPLETED, completed=True),
             project('corporate-com', 'Corporate AMR', rules.ONGOING, contract='COM'),
             project('corporate-bom', 'Corporate AMR', rules.ONGOING, contract='BOM'),
             project('plant', 'Plant Level AMR', rules.ONGOING),
             project('completed-plant', 'Plant Level AMR', rules.COMPLETED, completed=True),
             project('new', 'Plant Level AMR', rules.FORMULATION),
             project('dropped', 'Corporate AMR', rules.ONGOING, dropped=True)]
    monkeypatch.setattr(capex, 'portfolio', lambda db, access: items)
    db = FakeDb()
    capex.seed_rows_from_projects(db, None, SimpleNamespace(id='plan', fy='2026-27', plan_type='BE'))
    project_rows = [row for row in db.rows if row.project_id]
    assert {row.project_id for row in project_rows} == {'corporate', 'completed-corporate', 'plant', 'new'}
    assert all(row.months == [0.0] * 12 for row in project_rows)
