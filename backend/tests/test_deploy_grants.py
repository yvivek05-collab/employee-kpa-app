"""The Ubuntu server runs the app as kpa_app, which may delete only from the tables that
deploy/ubuntu/grants.sql lists. Locally the app has full rights, so a missing grant only
fails on the server (it once broke organisation chart editing there)."""
import re
from pathlib import Path
from app.models import (HierarchyPerson, HierarchyResponsibility, PositionAssignment,
                        ReportingRelationship, UserRole, AppraisalPeriod, LoginAttempt)

ROOT = Path(__file__).parents[2]
# Every model the application deletes rows from. Adding a delete elsewhere must add it here
# and to grants.sql; the source scan below catches a new file that starts deleting.
DELETED = [HierarchyPerson, HierarchyResponsibility, PositionAssignment, ReportingRelationship,
           UserRole, AppraisalPeriod, LoginAttempt]
FILES_THAT_DELETE = {"app/services/auth.py", "app/services/foundation.py", "app/services/hierarchy.py", "app/api/v1/workflow.py",
                     "app/services/team_roles.py",
                     "app/api/v1/platform.py",
                     # Project Monitoring (pm_* lists) and module allocation (role_permissions):
                     # covered by the GRANT DELETE lines for those tables in grants.sql.
                     "app/api/v1/monitoring.py", "app/api/v1/monitoring_capex.py", "app/api/v1/monitoring_comms.py",
                     "app/api/v1/monitoring_execution.py", "app/api/v1/monitoring_planning.py",
                     "app/api/v1/mm.py", "app/api/v1/home.py",
                     # Safety / Project PPM module Admin page: removes role_permissions links only.
                     "app/api/v1/registers.py",
                     # Role-Based Target Management access tab: removes role_permissions links only.
                     "app/api/v1/role_targets.py",
                     # Project Finance Admin (2026-11-20): removes role_permissions links only.
                     "app/api/v1/finance.py"}
# KPA Library complete deletion (services/kpa_purge.py, raw SQL DELETE): every KPA-linked table is granted.
KPA_PURGE_TABLES = {"kpa_definitions", "role_kpa_mappings", "project_kpa_mappings", "employee_kpa_plans", "monthly_performance",
                    "performance_evidence", "performance_history", "kpa_workflow_events", "kpa_target_revisions", "kpa_project_actuals",
                    "kpa_fy_targets", "kpa_fy_target_history", "annual_kpa_targets", "annual_kpa_target_history",
                    "annual_kpa_target_documents", "role_kpa_targets", "role_kpa_target_versions", "role_target_revisions",
                    "employee_role_targets", "employee_target_exceptions",
                    # Project-Manager KPAs (2026-11-21)
                    "kpa_pm_projects", "project_kpa_links", "project_kpa_targets", "project_kpa_target_history"}
# team_roles.py removes a reportee's KPA role and platform.py removes Company Admin grants:
# both delete only from user_roles, which is already granted.


def granted_deletes():
    sql = (ROOT / "deploy/ubuntu/grants.sql").read_text()
    tables = set()
    for match in re.finditer(r"GRANT DELETE ON ([^;]+?) TO kpa_app", sql):
        tables |= {t.strip() for t in match.group(1).split(",")}
    return tables


def test_grants_cover_every_table_the_app_deletes_from():
    missing = {m.__tablename__ for m in DELETED} - granted_deletes()
    assert missing == set(), f"add GRANT DELETE for {sorted(missing)} to deploy/ubuntu/grants.sql"


def test_kpa_complete_delete_tables_are_granted():
    """Every table linked to kpa_definitions (what kpa_purge walks) may be deleted from by kpa_app."""
    from app.db.base import Base
    import app.models  # noqa: F401
    graph: dict = {}
    for t in Base.metadata.tables.values():
        for fk in t.foreign_keys:
            graph.setdefault(fk.column.table.name, set()).add(t.name)
    seen, queue = {"kpa_definitions"}, ["kpa_definitions"]
    while queue:
        for child in graph.get(queue.pop(), ()):
            if child not in seen and child != "audit_logs":
                seen.add(child)
                queue.append(child)
    assert seen <= KPA_PURGE_TABLES, f"new KPA-linked tables need GRANT DELETE: {sorted(seen - KPA_PURGE_TABLES)}"
    assert KPA_PURGE_TABLES <= granted_deletes()


def test_no_new_code_deletes_rows_without_a_grant_review():
    backend = ROOT / "backend"
    found = {
        path.relative_to(backend).as_posix()
        for path in (backend / "app").rglob("*.py")
        if re.search(r"\b(db|session)\.delete\(|[^\w.]delete\([A-Z]\w*\)", path.read_text(encoding="utf-8"))
    }
    assert found == FILES_THAT_DELETE, "a file started or stopped deleting rows: update DELETED, FILES_THAT_DELETE and grants.sql"
