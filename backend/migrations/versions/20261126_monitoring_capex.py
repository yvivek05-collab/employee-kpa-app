"""Project Monitoring, stage 4: CAPEX (BE / RE plan versions, rows, monthly actuals, per-project summary).

Adds settings lock_be / lock_re and the permission window capex."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = '20261126_monitoring_capex'
down_revision = '20261125_monitoring_planning'
branch_labels = None
depends_on = None

CODES = [f"pm.capex.{a}" for a in ("view", "create", "edit", "delete", "approve")]


def upgrade():
    op.add_column('pm_settings', sa.Column('lock_be', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('pm_settings', sa.Column('lock_re', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'pm_capex',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), primary_key=True),
        sa.Column('fy', sa.String(7), primary_key=True),
        sa.Column('be', sa.Numeric(14, 4), nullable=False, server_default='0'),
        sa.Column('re', sa.Numeric(14, 4), nullable=False, server_default='0'),
        sa.Column('actual', sa.Numeric(14, 4), nullable=False, server_default='0'),
    )
    op.create_table(
        'pm_capex_plans',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('fy', sa.String(7), nullable=False),
        sa.Column('plan_type', sa.String(2), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(60), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='draft'),
        sa.Column('effective', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_by', sa.String(160), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('approved_by', sa.String(160)),
        sa.Column('approved_at', sa.DateTime(timezone=True)),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
        sa.UniqueConstraint('organization_id', 'fy', 'plan_type', 'version', name='uq_pm_capex_plan'),
        sa.CheckConstraint("plan_type IN ('BE','RE')", name='ck_pm_capex_type'),
        sa.CheckConstraint("status IN ('draft','approved','locked')", name='ck_pm_capex_status'),
    )
    op.create_table(
        'pm_capex_rows',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('pm_capex_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('parent_id', sa.String(36), sa.ForeignKey('pm_capex_rows.id', ondelete='CASCADE')),
        sa.Column('sort', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('label', sa.String(200), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='SET NULL')),
        sa.Column('months', sa.JSON(), nullable=False),
    )
    op.create_index('ix_pm_capexrows_plan', 'pm_capex_rows', ['plan_id'])
    op.create_table(
        'pm_capex_actuals',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), primary_key=True),
        sa.Column('fy', sa.String(7), primary_key=True),
        sa.Column('m', sa.Integer(), primary_key=True),
        sa.Column('amount', sa.Numeric(14, 4), nullable=False, server_default='0'),
        sa.Column('updated_by', sa.String(160)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint('m BETWEEN 0 AND 11', name='ck_pm_capex_month'),
    )
    conn = op.get_bind()
    existing = {r[0] for r in conn.execute(sa.text("SELECT code FROM permissions WHERE code LIKE 'pm.capex.%'"))}
    for code in CODES:
        if code not in existing:
            conn.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"), {"id": str(uuid.uuid4()), "code": code})


def downgrade():
    conn = op.get_bind()
    codes = ", ".join(f"'{c}'" for c in CODES)
    conn.execute(sa.text(f"DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN ({codes}))"))
    conn.execute(sa.text(f"DELETE FROM permissions WHERE code IN ({codes})"))
    for table in ('pm_capex_actuals', 'pm_capex_rows', 'pm_capex_plans', 'pm_capex'):
        op.drop_table(table)
    op.drop_column('pm_settings', 'lock_re')
    op.drop_column('pm_settings', 'lock_be')
