"""Project-Manager KPAs, project KPA targets and upload reconciliation (2026-11-21).

* kpa_definitions.assign_to_pm / pm_scope: a project-wise KPA can go to each project's Project Manager
  (Project Monitoring) instead of the holders of a project-specific role. Nothing existing changes:
  every KPA starts with assign_to_pm = false.
* employee_business_roles.source: "pm" marks the assignments created for Project Managers.
* kpa_pm_projects, project_kpa_links, project_kpa_targets (+ history), upload_batches.
No existing row is changed or removed."""
from alembic import op
import sqlalchemy as sa

revision = '20261213_pm_project_kpas'
down_revision = '20261212_monitoring_reports'
branch_labels = None
depends_on = None


def tracked():
    return [
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by', sa.String(36), nullable=True),
        sa.Column('updated_by', sa.String(36), nullable=True),
    ]


def upgrade():
    op.add_column('kpa_definitions', sa.Column('assign_to_pm', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('kpa_definitions', sa.Column('pm_scope', sa.String(10), nullable=False, server_default='ongoing'))
    op.add_column('employee_business_roles', sa.Column('source', sa.String(20), nullable=True))

    op.create_table(
        'kpa_pm_projects', *tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('kpa_id', sa.String(36), sa.ForeignKey('kpa_definitions.id'), nullable=False, index=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint('kpa_id', 'project_id', name='uq_kpa_pm_project'),
    )
    op.create_table(
        'project_kpa_links', *tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('kpa_id', sa.String(36), sa.ForeignKey('kpa_definitions.id'), nullable=False),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False, index=True),
        sa.Column('assignment_id', sa.String(36), sa.ForeignKey('employee_business_roles.id'), nullable=False),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('employee_kpa_plans.id'), nullable=False, index=True),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_to', sa.Date(), nullable=True),
        sa.Column('status', sa.String(10), nullable=False, server_default='Active'),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('ended_reason', sa.Text(), nullable=True),
        sa.Column('ended_by', sa.String(36), nullable=True),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status in ('Active','Ended')", name='ck_pkl_status'),
        sa.CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='ck_pkl_dates'),
    )
    op.create_index('ix_pkl_project_kpa', 'project_kpa_links', ['organization_id', 'project_id', 'kpa_id', 'status'])
    op.create_table(
        'project_kpa_targets', *tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('cycle_id', sa.String(36), sa.ForeignKey('appraisal_cycles.id'), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False),
        sa.Column('kpa_id', sa.String(36), sa.ForeignKey('kpa_definitions.id'), nullable=False),
        sa.Column('target_type', sa.String(20), nullable=False, server_default='Number'),
        sa.Column('target_value', sa.String(200), nullable=False),
        sa.Column('unit', sa.String(60), nullable=False, server_default=''),
        sa.Column('frequency', sa.String(20), nullable=False, server_default='Monthly'),
        sa.Column('weightage', sa.Numeric(6, 2), nullable=False),
        sa.Column('measurement_method', sa.Text(), nullable=False, server_default=''),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_to', sa.Date(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='Draft'),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
        sa.Column('revision_no', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('approved_values', sa.JSON(), nullable=True),
        sa.Column('approved_by', sa.String(36), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('cycle_id', 'project_id', 'kpa_id', name='uq_project_kpa_target'),
        sa.CheckConstraint("status in ('Draft','Approved','Inactive')", name='ck_pkt_status'),
        sa.CheckConstraint("frequency in ('Monthly','Quarterly','Half-Yearly','Annual')", name='ck_pkt_frequency'),
        sa.CheckConstraint('weightage >= 0 AND weightage <= 100', name='ck_pkt_weightage'),
        sa.CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='ck_pkt_dates'),
    )
    op.create_table(
        'project_kpa_target_history',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('target_id', sa.String(36), sa.ForeignKey('project_kpa_targets.id'), nullable=False, index=True),
        sa.Column('action', sa.String(30), nullable=False),
        sa.Column('old', sa.JSON(), nullable=True),
        sa.Column('new', sa.JSON(), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('actor_id', sa.String(36), nullable=True),
        sa.Column('actor_name', sa.String(160), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        'upload_batches',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('module', sa.String(40), nullable=False),
        sa.Column('context', sa.JSON(), nullable=True),
        sa.Column('file_name', sa.String(240), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='Previewed'),
        sa.Column('counts', sa.JSON(), nullable=False),
        sa.Column('columns', sa.JSON(), nullable=False),
        sa.Column('rows', sa.JSON(), nullable=False),
        sa.Column('decisions', sa.JSON(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('created_by', sa.String(36), nullable=True),
        sa.Column('created_by_name', sa.String(160), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('applied_by', sa.String(36), nullable=True),
        sa.Column('applied_by_name', sa.String(160), nullable=True),
        sa.Column('applied_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_upload_batches_org_time', 'upload_batches', ['organization_id', 'created_at'])
    conn = op.get_bind()
    if conn.dialect.name == 'postgresql':
        # The runtime role needs the new tables (grants.sql is also re-run on deploy).
        conn.execute(sa.text("""
            DO $$ BEGIN
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kpa_app') THEN
                GRANT SELECT, INSERT, UPDATE ON kpa_pm_projects, project_kpa_links, project_kpa_targets,
                  project_kpa_target_history, upload_batches TO kpa_app;
                GRANT DELETE ON kpa_pm_projects, project_kpa_links, project_kpa_targets, project_kpa_target_history TO kpa_app;
              END IF;
            END $$;"""))


def downgrade():
    op.drop_index('ix_upload_batches_org_time', table_name='upload_batches')
    op.drop_table('upload_batches')
    op.drop_table('project_kpa_target_history')
    op.drop_table('project_kpa_targets')
    op.drop_index('ix_pkl_project_kpa', table_name='project_kpa_links')
    op.drop_table('project_kpa_links')
    op.drop_table('kpa_pm_projects')
    op.drop_column('employee_business_roles', 'source')
    op.drop_column('kpa_definitions', 'pm_scope')
    op.drop_column('kpa_definitions', 'assign_to_pm')
