"""Suite change request of 2026-11-19.

* pm_projects.pr_no / po_no: Purchase Requisition and Purchase Order numbers (CAPEX shows PR No.,
  then PO No. after contract signing; the registration number stays the internal key).
* structure_editors: employees nominated by Admin to create / edit the Organisation Structure.
* safety_records / ppm_records (+ append-only history): the Safety and Project PPM modules.
* pm_expert_opinions: Expert Opinion notes per project on S-Curve Planning (append-only).
* kpa_fy_targets (+ history): financial-year KPA target sheet (Apr–Mar) for every KPA in the library.
"""
from alembic import op
import sqlalchemy as sa

revision = '20261203_suite_changes'
down_revision = '20261202_role_targets'
branch_labels = None
depends_on = None


def register_tables(name: str):
    op.create_table(
        f'{name}_records',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False, index=True),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('seq', sa.Integer(), nullable=False),
        sa.Column('ref_no', sa.String(40), nullable=False),
        sa.Column('title', sa.String(300), nullable=False),
        sa.Column('event_date', sa.Date(), nullable=False),
        sa.Column('state', sa.String(30), nullable=False),
        sa.Column('owner_id', sa.String(36), sa.ForeignKey('users.id')),
        sa.Column('due_date', sa.Date()),
        sa.Column('closed_on', sa.Date()),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='Active'),
        sa.Column('archive_reason', sa.Text()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_by', sa.String(36)),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('organization_id', 'kind', 'seq', name=f'uq_{name}_records_seq'),
        sa.CheckConstraint("status IN ('Active','Archived')", name=f'ck_{name}_records_status'),
    )
    op.create_index(f'ix_{name}_records_kind', f'{name}_records', ['organization_id', 'kind'])
    op.create_table(
        f'{name}_record_history',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('record_id', sa.String(36), sa.ForeignKey(f'{name}_records.id'), nullable=False, index=True),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('by_id', sa.String(36)),
        sa.Column('by_name', sa.String(160), nullable=False),
        sa.Column('action', sa.String(40), nullable=False),
        sa.Column('changes', sa.JSON(), nullable=False),
        sa.Column('remark', sa.Text(), nullable=False, server_default=''),
    )


def upgrade():
    op.add_column('pm_projects', sa.Column('pr_no', sa.String(60)))
    op.add_column('pm_projects', sa.Column('po_no', sa.String(60)))
    op.create_table(
        'structure_editors',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('updated_by', sa.String(36)),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False),
        sa.Column('reason', sa.Text()),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('revoked_at', sa.DateTime(timezone=True)),
        sa.Column('revoked_by', sa.String(36)),
    )
    register_tables('safety')
    register_tables('ppm')
    op.create_table(
        'pm_expert_opinions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False, index=True),
        sa.Column('fy', sa.String(10)),
        sa.Column('expert', sa.String(160), nullable=False, server_default=''),
        sa.Column('opinion', sa.Text(), nullable=False),
        sa.Column('by_id', sa.String(36)),
        sa.Column('by_name', sa.String(160), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        'kpa_fy_targets',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('updated_by', sa.String(36)),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('cycle_id', sa.String(36), sa.ForeignKey('appraisal_cycles.id'), nullable=False),
        sa.Column('kpa_id', sa.String(36), sa.ForeignKey('kpa_definitions.id'), nullable=False),
        sa.Column('months', sa.JSON(), nullable=False),
        sa.Column('annual', sa.Numeric(20, 4)),
        sa.Column('remarks', sa.Text()),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('cycle_id', 'kpa_id', name='uq_kpa_fy_target_cycle_kpa'),
    )
    op.create_table(
        'kpa_fy_target_history',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('target_id', sa.String(36), sa.ForeignKey('kpa_fy_targets.id'), nullable=False, index=True),
        sa.Column('source', sa.String(20), nullable=False),
        sa.Column('old', sa.JSON()),
        sa.Column('new', sa.JSON()),
        sa.Column('actor_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    for t in ('kpa_fy_target_history', 'kpa_fy_targets', 'pm_expert_opinions', 'ppm_record_history', 'ppm_records',
              'safety_record_history', 'safety_records', 'structure_editors'):
        op.drop_table(t)
    op.drop_column('pm_projects', 'po_no')
    op.drop_column('pm_projects', 'pr_no')
