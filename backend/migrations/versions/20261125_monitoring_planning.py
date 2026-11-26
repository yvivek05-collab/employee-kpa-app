"""Project Monitoring, stage 3: S-Curve plans and activities, Daily Progress Report.

Adds settings dpr_backdate_days and fy_open, and the permission windows scurve, dpr,
progress_summary."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = '20261125_monitoring_planning'
down_revision = '20261124_app_name'
branch_labels = None
depends_on = None

WINDOWS = ["scurve", "dpr", "progress_summary"]
ACTIONS = ["view", "create", "edit", "delete", "approve"]
CODES = [f"pm.{w}.{a}" for w in WINDOWS for a in ACTIONS]


def upgrade():
    op.add_column('pm_settings', sa.Column('dpr_backdate_days', sa.Integer(), nullable=False, server_default='7'))
    op.add_column('pm_settings', sa.Column('fy_open', sa.JSON()))
    op.create_table(
        'pm_scurve_plans',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('fy', sa.String(7), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('name', sa.String(60), nullable=False),
        sa.Column('status', sa.String(12), nullable=False, server_default='draft'),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('source_plan_id', sa.String(36)),
        sa.Column('created_by', sa.String(160), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('published_by', sa.String(160)),
        sa.Column('published_at', sa.DateTime(timezone=True)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('project_id', 'fy', 'version', name='uq_pm_plan_version'),
        sa.CheckConstraint("status IN ('draft','published')", name='ck_pm_plan_status'),
    )
    op.create_index('ix_pm_plans_project', 'pm_scurve_plans', ['project_id', 'fy'])
    op.create_table(
        'pm_plan_activities',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('pm_scurve_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('grp', sa.String(120), nullable=False, server_default=''),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('uom', sa.String(30), nullable=False, server_default=''),
        sa.Column('scope_qty', sa.Numeric(16, 4), nullable=False, server_default='0'),
        sa.Column('weight', sa.Numeric(7, 4), nullable=False, server_default='0'),
        sa.Column('actual_till_last_fy', sa.Numeric(16, 4), nullable=False, server_default='0'),
        sa.Column('start', sa.Date()),
        sa.Column('finish', sa.Date()),
        sa.Column('expected_finish', sa.Date()),
        sa.Column('sort', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('appendix_id', sa.String(36)),
        sa.Column('base_locked', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('lineage', sa.String(36)),
        sa.Column('months', sa.JSON(), nullable=False),
    )
    op.create_index('ix_pm_planact_plan', 'pm_plan_activities', ['plan_id'])
    op.create_table(
        'pm_dpr_entries',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('pm_scurve_plans.id', ondelete='SET NULL')),
        sa.Column('on_date', sa.Date(), nullable=False),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
        sa.Column('by_name', sa.String(160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('project_id', 'on_date', name='uq_pm_dpr_day'),
    )
    op.create_index('ix_pm_dpr_date', 'pm_dpr_entries', ['on_date'])
    op.create_table(
        'pm_dpr_actuals',
        sa.Column('entry_id', sa.String(36), sa.ForeignKey('pm_dpr_entries.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('activity_id', sa.String(36), sa.ForeignKey('pm_plan_activities.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('qty', sa.Numeric(16, 4), nullable=False, server_default='0'),
        sa.Column('details', sa.Text(), nullable=False, server_default=''),
    )
    op.create_index('ix_pm_dpract_activity', 'pm_dpr_actuals', ['activity_id'])
    op.create_table(
        'pm_dpr_manpower',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('entry_id', sa.String(36), sa.ForeignKey('pm_dpr_entries.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('contractor', sa.String(120), nullable=False),
        sa.Column('category', sa.String(30), nullable=False, server_default='Skilled'),
        sa.Column('count', sa.Integer(), nullable=False, server_default='0'),
    )
    conn = op.get_bind()
    existing = {r[0] for r in conn.execute(sa.text("SELECT code FROM permissions WHERE code LIKE 'pm.%'"))}
    for code in CODES:
        if code not in existing:
            conn.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"), {"id": str(uuid.uuid4()), "code": code})


def downgrade():
    conn = op.get_bind()
    codes = ", ".join(f"'{c}'" for c in CODES)
    conn.execute(sa.text(f"DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN ({codes}))"))
    conn.execute(sa.text(f"DELETE FROM permissions WHERE code IN ({codes})"))
    for table in ('pm_dpr_manpower', 'pm_dpr_actuals', 'pm_dpr_entries', 'pm_plan_activities', 'pm_scurve_plans'):
        op.drop_table(table)
    op.drop_column('pm_settings', 'fy_open')
    op.drop_column('pm_settings', 'dpr_backdate_days')
