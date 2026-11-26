"""Project Monitoring, stage 1: lifecycle, approval processes, history, settings.

Monitoring data of each shared Project List project lives in pm_projects (one row per
project). Permissions pm.<window>.<action> are added so roles from Users & Roles can be
given Project Monitoring access."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = '20261122_project_monitoring'
down_revision = '20261121_owner_flag'
branch_labels = None
depends_on = None

WINDOWS = ["dashboard", "projects", "formulation", "stage1", "tendering", "stage2", "ongoing", "completed", "archived", "admin"]
ACTIONS = ["view", "create", "edit", "delete", "approve"]
CODES = [f"pm.{w}.{a}" for w in WINDOWS for a in ACTIONS] + ["pm.all_projects"]


def upgrade():
    op.create_table(
        'pm_projects',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('project_no', sa.String(60), nullable=False),
        sa.Column('stage', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('route', sa.String(12), nullable=False, server_default='plant'),
        sa.Column('dropped', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('dept_name', sa.String(120)),
        sa.Column('expected_finish', sa.Date()),
        sa.Column('delay_reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('parent_id', sa.String(36), sa.ForeignKey('projects.id')),
        sa.Column('progress', sa.Numeric(6, 2), nullable=False, server_default='0'),
        sa.Column('registered_on', sa.Date()),
        sa.Column('completed_on', sa.Date()),
        sa.Column('commissioned_on', sa.Date()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('organization_id', 'project_no', name='uq_pm_projects_no'),
        sa.CheckConstraint('stage BETWEEN 0 AND 8', name='ck_pm_projects_stage'),
        sa.CheckConstraint("route IN ('plant','corporate','board')", name='ck_pm_projects_route'),
    )
    op.create_table(
        'pm_workflow_steps',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('key', sa.String(80), nullable=False),
        sa.Column('stage_key', sa.String(20), nullable=False),
        sa.Column('no', sa.String(10), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('plant', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('corporate', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('board', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('data_field', sa.String(10), nullable=False, server_default='Date'),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('sort', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('system', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint('organization_id', 'key', name='uq_pm_steps_key'),
    )
    op.create_table(
        'pm_approval_values',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), primary_key=True),
        sa.Column('step_key', sa.String(80), primary_key=True),
        sa.Column('on_date', sa.Date()),
        sa.Column('gross', sa.Numeric(14, 4)),
        sa.Column('net_itc', sa.Numeric(14, 4)),
        sa.Column('remark', sa.Text(), nullable=False, server_default=''),
        sa.Column('updated_by', sa.String(160)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        'pm_history',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('on_date', sa.Date(), nullable=False),
        sa.Column('from_stage', sa.String(40), nullable=False, server_default=''),
        sa.Column('to_stage', sa.String(40), nullable=False),
        sa.Column('action', sa.String(200), nullable=False),
        sa.Column('by_name', sa.String(160), nullable=False),
        sa.Column('remark', sa.Text(), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_pm_history_project', 'pm_history', ['project_id'])
    op.create_table(
        'pm_progress_log',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('on_date', sa.Date(), nullable=False),
        sa.Column('pct', sa.Numeric(6, 2), nullable=False),
    )
    op.create_index('ix_pm_progress_project', 'pm_progress_log', ['project_id', 'on_date'])
    op.create_table(
        'pm_settings',
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), primary_key=True),
        sa.Column('amr_threshold', sa.Numeric(6, 2), nullable=False, server_default='30'),
        sa.Column('id_prefix', sa.String(20), nullable=False, server_default='RSP'),
    )
    conn = op.get_bind()
    existing = {r[0] for r in conn.execute(sa.text("SELECT code FROM permissions WHERE code LIKE 'pm.%'"))}
    for code in CODES:
        if code not in existing:
            conn.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"), {"id": str(uuid.uuid4()), "code": code})


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code LIKE 'pm.%')"))
    conn.execute(sa.text("DELETE FROM permissions WHERE code LIKE 'pm.%'"))
    for table in ('pm_settings', 'pm_progress_log', 'pm_history', 'pm_approval_values', 'pm_workflow_steps', 'pm_projects'):
        op.drop_table(table)
