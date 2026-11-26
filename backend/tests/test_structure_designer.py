from test_performance import post, BASE
from test_foundation import employee


def test_versioned_structure_cycles_publishing_and_exports(admin):
    base = BASE + "/structures"
    level = post(admin, base + "/levels", {"code": "UNIT", "name": "Unit"})
    version = post(
        admin, base, {"effective_from": "2026-01-01", "reason": "Initial structure"}
    )
    key = version["id"]

    def revision():
        return admin.get(base + "/" + key).json()["data"]["structure"]["version"]

    root = post(
        admin,
        base + "/" + key + "/nodes",
        {
            "code": "RSP",
            "name": "Rourkela Steel Plant",
            "type_id": level["id"],
            "effective_from": "2026-01-01",
            "reason": "Add root",
            "version": revision(),
        },
    )
    child = post(
        admin,
        base + "/" + key + "/nodes",
        {
            "code": "SHOP",
            "name": "Production Shop",
            "parent_id": root["id"],
            "type_id": level["id"],
            "effective_from": "2026-01-01",
            "reason": "Add department",
            "version": revision(),
        },
    )
    assert (
        admin.put(
            base + "/" + key + "/nodes/" + root["id"],
            json={
                "code": "RSP",
                "name": "Rourkela Steel Plant",
                "parent_id": child["id"],
                "type_id": level["id"],
                "effective_from": "2026-01-01",
                "reason": "Invalid cycle",
                "version": revision(),
            },
        ).status_code
        == 422
    )

    for action in ["submit", "approve", "publish"]:
        post(
            admin,
            base + "/" + key + "/actions/" + action,
            {"version": revision(), "reason": "Approved test change"},
        )
    assert (
        admin.put(
            base + "/" + key + "/nodes/" + root["id"],
            json={
                "code": "RSP",
                "name": "Changed root",
                "type_id": level["id"],
                "effective_from": "2026-01-01",
                "reason": "Illegal edit",
                "version": revision(),
            },
        ).status_code
        == 409
    )
    for format, prefix in [
        ("pdf", b"%PDF"),
        ("png", b"\x89PNG"),
        ("svg", b"<svg"),
        ("xlsx", b"PK"),
        ("csv", b"\xef\xbb\xbf"),
    ]:
        response = admin.get(base + "/" + key + "/export/" + format)
        assert response.status_code == 200, (
            response.text[:200] if format in ("svg", "csv") else response.status_code
        )
        assert response.content.startswith(prefix)
    clone = post(
        admin,
        base,
        {"effective_from": "2026-02-01", "source_id": key, "reason": "Next version"},
    )
    data = admin.get(base + "/" + clone["id"]).json()["data"]
    assert len(data["nodes"]) == 2 and data["structure"]["status"] == "Draft"
    cloned_root = next(n for n in data["nodes"] if n["code"] == "RSP")
    assert cloned_root["id"] != root["id"]
    assert (
        next(n for n in data["nodes"] if n["code"] == "SHOP")["parent_id"]
        == cloned_root["id"]
    )

def test_employee_edit_preserves_officers_and_published_structure_assigns_them(admin):
    manager=post(admin,'/api/v1/employees',employee('OFFICER'))
    newer=post(admin,'/api/v1/employees',employee('NEW_OFFICER'))
    worker=post(admin,'/api/v1/employees',employee('WORKER',plant_employee_id='LOCAL_WORKER',reporting_officer_id=manager['id'],reviewing_officer_id=manager['id']))
    result=admin.put('/api/v1/employees/'+worker['id'],json={'employee_number':'WORKER','full_name':'Updated Worker','plant_employee_id':'LOCAL_WORKER','email':worker['email'],'mobile':'0999999999','version':worker['version']})
    assert result.status_code==200,result.text
    details=admin.get('/api/v1/employees/'+worker['id']).json()['data']
    assert details['reporting_officer_id']==manager['id'] and details['reviewing_officer_id']==manager['id']
    base=BASE+'/structures';level=post(admin,base+'/levels',{'code':'COMPANY','name':'Company'})
    version=post(admin,base,{'effective_from':'2026-01-01','reason':'Assign reporting officers separately'})
    key=version['id']
    def revision():return admin.get(base+'/'+key).json()['data']['structure']['version']
    post(admin,base+'/'+key+'/nodes',{'code':'RSP','name':'Rourkela Steel Plant','type_id':level['id'],'effective_from':'2026-01-01','reason':'Organization root','version':revision()})
    for relationship in ['REPORTING_OFFICER','REVIEWING_OFFICER']:
        post(admin,base+'/'+key+'/reporting',{'employee_id':worker['id'],'manager_id':newer['id'],'relationship_type':relationship,'effective_from':'2026-01-01','reason':'Officer appointment','version':revision()})
    assert admin.get('/api/v1/employees/'+worker['id']).json()['data']['reporting_officer_id']==manager['id']
    for action in ['submit','approve','publish']:post(admin,base+'/'+key+'/actions/'+action,{'version':revision(),'reason':'Confirm officer appointment'})
    details=admin.get('/api/v1/employees/'+worker['id']).json()['data']
    assert details['reporting_officer_sail_id']=='NEW_OFFICER' and details['reviewing_officer_sail_id']=='NEW_OFFICER'
