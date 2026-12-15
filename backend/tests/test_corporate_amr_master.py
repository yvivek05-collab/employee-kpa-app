from app.models import PmCapex, PmCorporateAmr, PmContract
from app.services import monitoring_rules as R
from datetime import date
from test_performance import post


def test_corporate_master_loads_and_preserves_financial_data(admin, db):
    path = "/api/v1/monitoring/amr/corporate"
    response = admin.get(path)
    assert response.status_code == 200, response.text
    project = post(admin, "/api/v1/monitoring/projects/quick", {"name":"Corporate AMR example", "cost":50})
    fy = response.json()["data"]["fy"]
    db.add(PmCorporateAmr(project_id=project["id"], executing_agency="Example agency", remarks="Existing"))
    existing = db.get(PmCapex, (project["id"], fy))
    if not existing:
        existing = PmCapex(project_id=project["id"], fy=fy)
        db.add(existing)
    existing.be, existing.re, existing.actual = 10, 12, 4
    db.commit()
    response = admin.get(path)
    assert response.status_code == 200, response.text
    row = next(r for r in response.json()["data"]["rows"] if r["id"] == project["id"])
    assert (row["be"], row["re"], row["actual"], row["cumActual"]) == (10, 12, 4, 4)
    assert row["executing_agency"] == "Example agency"
