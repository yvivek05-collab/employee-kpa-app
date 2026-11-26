"""Project Monitoring, stage 2: contracts, Appendix-2, billing schedule, Corporate / Plant Level AMR.

Adds settings lock_backdated and appendix_lock_after_publish, and the permission windows
contracts, billing, corporate_amr, plant_amr_master, plant_amr_scheme."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = '20261123_monitoring_execution'
down_revision = '20261122_project_monitoring'
branch_labels = None
depends_on = None

WINDOWS = ["contracts", "billing", "corporate_amr", "plant_amr_master", "plant_amr_scheme"]
ACTIONS = ["view", "create", "edit", "delete", "approve"]
CODES = [f"pm.{w}.{a}" for w in WINDOWS for a in ACTIONS]


def upgrade():
    op.add_column('pm_settings', sa.Column('lock_backdated', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column('pm_settings', sa.Column('appendix_lock_after_publish', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table(
        'pm_contracts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('contract_no', sa.String(60), nullable=False),
        sa.Column('contractor', sa.String(200), nullable=False, server_default=''),
        sa.Column('executing_agency', sa.String(200), nullable=False, server_default=''),
        sa.Column('award_date', sa.Date()),
        sa.Column('value', sa.Numeric(14, 4), nullable=False, server_default='0'),
        sa.Column('start', sa.Date()),
        sa.Column('finish', sa.Date()),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
    )
    op.create_index('ix_pm_contracts_project', 'pm_contracts', ['project_id'])
    op.create_table(
        'pm_appendix_activities',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('contract_id', sa.String(36), sa.ForeignKey('pm_contracts.id', ondelete='SET NULL')),
        sa.Column('grp', sa.String(120), nullable=False, server_default=''),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('uom', sa.String(30), nullable=False, server_default=''),
        sa.Column('scope_qty', sa.Numeric(16, 4), nullable=False, server_default='0'),
        sa.Column('weight', sa.Numeric(7, 4), nullable=False, server_default='0'),
        sa.Column('start', sa.Date()),
        sa.Column('finish', sa.Date()),
        sa.Column('sort', sa.Integer(), nullable=False, server_default='0'),
    )
    op.create_index('ix_pm_appendix_project', 'pm_appendix_activities', ['project_id'])
    op.create_table(
        'pm_billing_milestones',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('contract_id', sa.String(36), sa.ForeignKey('pm_contracts.id', ondelete='SET NULL')),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('weight', sa.Numeric(7, 4), nullable=False, server_default='0'),
        sa.Column('amount', sa.Numeric(14, 4), nullable=False, server_default='0'),
        sa.Column('due_date', sa.Date()),
        sa.Column('completion_date', sa.Date()),
        sa.Column('status', sa.String(12), nullable=False, server_default='Pending'),
        sa.Column('billed_date', sa.Date()),
        sa.Column('paid_date', sa.Date()),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
        sa.Column('sort', sa.Integer(), nullable=False, server_default='0'),
        sa.CheckConstraint("status IN ('Pending','Due','Completed','Billed','Paid')", name='ck_pm_billing_status'),
    )
    op.create_index('ix_pm_billing_project', 'pm_billing_milestones', ['project_id'])
    op.create_table(
        'pm_corporate_amr',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), primary_key=True),
        sa.Column('executing_agency', sa.String(200), nullable=False, server_default=''),
        sa.Column('sanction_letter_no', sa.String(120), nullable=False, server_default=''),
        sa.Column('sanction_date', sa.Date()),
        sa.Column('anticipated_cost', sa.Numeric(14, 4)),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
        sa.Column('updated_by', sa.String(160)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        'pm_plant_amr',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), primary_key=True),
        sa.Column('scheme_no', sa.String(120), nullable=False, server_default=''),
        sa.Column('executing_agency', sa.String(200), nullable=False, server_default=''),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
        sa.Column('updated_by', sa.String(160)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        'pm_plant_amr_monthly',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), primary_key=True),
        sa.Column('month', sa.String(7), primary_key=True),
        sa.Column('physical_progress', sa.Numeric(6, 2)),
        sa.Column('expected_finish', sa.Date()),
        sa.Column('edc', sa.Numeric(14, 4)),
        sa.Column('idc', sa.Numeric(14, 4)),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
        sa.Column('updated_by', sa.String(160)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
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
    for table in ('pm_plant_amr_monthly', 'pm_plant_amr', 'pm_corporate_amr', 'pm_billing_milestones', 'pm_appendix_activities', 'pm_contracts'):
        op.drop_table(table)
    op.drop_column('pm_settings', 'appendix_lock_after_publish')
    op.drop_column('pm_settings', 'lock_backdated')
