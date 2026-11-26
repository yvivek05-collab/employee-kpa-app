"""Project Monitoring reports (2026-11-21).

* pm_capex.opening: cumulative expenditure up to the previous FY (entered by Finance), used by the MoS / PMC reports.
* Permission window "reports" (pm.reports.view … approve)."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = '20261212_monitoring_reports'
down_revision = '20261211_project_finance'
branch_labels = None
depends_on = None

CODES = [f"pm.reports.{a}" for a in ("view", "create", "edit", "delete", "approve")]


def upgrade():
    op.add_column('pm_capex', sa.Column('opening', sa.Numeric(14, 4), nullable=True))
    conn = op.get_bind()
    existing = {r[0] for r in conn.execute(sa.text("SELECT code FROM permissions WHERE code LIKE 'pm.reports.%'"))}
    for code in CODES:
        if code not in existing:
            conn.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"), {"id": str(uuid.uuid4()), "code": code})
    # Everyone who can see the Monitoring dashboard may view reports (Admin can narrow it in Roles & Permissions).
    conn.execute(sa.text("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT DISTINCT rp.role_id, (SELECT id FROM permissions WHERE code = 'pm.reports.view')
        FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id
        WHERE p.code = 'pm.dashboard.view'
          AND NOT EXISTS (SELECT 1 FROM role_permissions x WHERE x.role_id = rp.role_id
                          AND x.permission_id = (SELECT id FROM permissions WHERE code = 'pm.reports.view'))"""))


def downgrade():
    conn = op.get_bind()
    codes = ", ".join(f"'{c}'" for c in CODES)
    conn.execute(sa.text(f"DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN ({codes}))"))
    conn.execute(sa.text(f"DELETE FROM permissions WHERE code IN ({codes})"))
    op.drop_column('pm_capex', 'opening')
