"""Role-Based Target Management: Role–KPA–Target Master, versions, revisions, employee targets,
employee-specific exceptions, bulk uploads, append-only audit; permissions targets.rkt.*."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = '20261202_role_targets'
down_revision = '20261201_custom_tables'
branch_labels = None
depends_on = None

CODES = ["targets.rkt.manage", "targets.rkt.approve", "targets.rkt.override"]


def tracked():
    return [
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('updated_by', sa.String(36)),
    ]


def upgrade():
    op.create_table(
        'role_kpa_targets', *tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('cycle_id', sa.String(36), sa.ForeignKey('appraisal_cycles.id'), nullable=False),
        sa.Column('department_id', sa.String(36), sa.ForeignKey('organization_nodes.id')),
        sa.Column('department_key', sa.String(36), nullable=False, server_default='ALL'),
        sa.Column('role_id', sa.String(36), sa.ForeignKey('business_roles.id'), nullable=False),
        sa.Column('kpa_id', sa.String(36), sa.ForeignKey('kpa_definitions.id'), nullable=False),
        sa.Column('kpa_code', sa.String(40), nullable=False),
        sa.Column('kpa_name', sa.String(160), nullable=False),
        sa.Column('kpa_category', sa.String(40), nullable=False, server_default='Other'),
        sa.Column('target_description', sa.Text(), nullable=False, server_default=''),
        sa.Column('frequency', sa.String(20), nullable=False),
        sa.Column('target_type', sa.String(20), nullable=False),
        sa.Column('target_value', sa.String(200), nullable=False),
        sa.Column('unit', sa.String(60), nullable=False, server_default=''),
        sa.Column('weightage', sa.Numeric(6, 2), nullable=False),
        sa.Column('measurement_method', sa.Text(), nullable=False, server_default=''),
        sa.Column('evidence_requirement', sa.String(20), nullable=False, server_default='Optional'),
        sa.Column('evidence_note', sa.Text(), nullable=False, server_default=''),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_to', sa.Date()),
        sa.Column('status', sa.String(20), nullable=False, server_default='Draft'),
        sa.Column('approval_remarks', sa.Text()),
        sa.Column('duplicate_override', sa.Text()),
        sa.Column('weightage_override', sa.Text()),
        sa.Column('revision_no', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('submitted_by', sa.String(36)),
        sa.Column('submitted_at', sa.DateTime(timezone=True)),
        sa.Column('approved_by', sa.String(36)),
        sa.Column('approved_at', sa.DateTime(timezone=True)),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('organization_id', 'cycle_id', 'department_key', 'role_id', 'kpa_id', name='uq_role_kpa_target'),
        sa.CheckConstraint("status in ('Draft','Submitted','Approved','Active','Inactive')", name='ck_rkt_status'),
        sa.CheckConstraint("frequency in ('Monthly','Quarterly','Half-Yearly','Annual')", name='ck_rkt_frequency'),
        sa.CheckConstraint("target_type in ('Number','Percentage','Amount','Text','Milestone','Formula')", name='ck_rkt_type'),
        sa.CheckConstraint('weightage >= 0 AND weightage <= 100', name='ck_rkt_weightage'),
        sa.CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='ck_rkt_dates'),
    )
    op.create_index('ix_rkt_role_cycle', 'role_kpa_targets', ['organization_id', 'cycle_id', 'role_id'])
    op.create_table(
        'role_kpa_target_versions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('line_id', sa.String(36), sa.ForeignKey('role_kpa_targets.id'), nullable=False, index=True),
        sa.Column('revision_no', sa.Integer(), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('apply_mode', sa.String(10), nullable=False, server_default='new'),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('approved_by', sa.String(36)),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('line_id', 'revision_no', name='uq_rkt_version'),
    )
    op.create_table(
        'role_target_revisions', *tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('line_id', sa.String(36), sa.ForeignKey('role_kpa_targets.id'), nullable=False, index=True),
        sa.Column('base_revision_no', sa.Integer(), nullable=False),
        sa.Column('old_values', sa.JSON(), nullable=False),
        sa.Column('new_values', sa.JSON(), nullable=False),
        sa.Column('apply_mode', sa.String(10), nullable=False),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False, server_default='Pending'),
        sa.Column('decided_by', sa.String(36)),
        sa.Column('decided_at', sa.DateTime(timezone=True)),
        sa.Column('decision_remarks', sa.Text()),
        sa.Column('affected_employees', sa.Integer(), nullable=False, server_default='0'),
        sa.CheckConstraint("status in ('Pending','Approved','Rejected','Withdrawn')", name='ck_rtr_status'),
        sa.CheckConstraint("apply_mode in ('new','all')", name='ck_rtr_mode'),
    )
    op.create_table(
        'employee_role_targets', *tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False, index=True),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('employee_kpa_plans.id'), nullable=False),
        sa.Column('cycle_id', sa.String(36), sa.ForeignKey('appraisal_cycles.id'), nullable=False),
        sa.Column('line_id', sa.String(36), sa.ForeignKey('role_kpa_targets.id'), nullable=False, index=True),
        sa.Column('revision_no', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(10), nullable=False, server_default='Role'),
        sa.Column('exception_id', sa.String(36)),
        sa.Column('target_value', sa.String(200), nullable=False),
        sa.Column('weightage', sa.Numeric(6, 2), nullable=False),
        sa.Column('frequency', sa.String(20), nullable=False),
        sa.Column('target_type', sa.String(20), nullable=False),
        sa.Column('unit', sa.String(60), nullable=False, server_default=''),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('plan_id', 'cycle_id', name='uq_employee_role_target'),
        sa.CheckConstraint("source in ('Role','Exception','Legacy')", name='ck_ert_source'),
    )
    op.create_table(
        'employee_target_exceptions', *tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False, index=True),
        sa.Column('employee_number', sa.String(40), nullable=False),
        sa.Column('employee_name', sa.String(160), nullable=False),
        sa.Column('cycle_id', sa.String(36), sa.ForeignKey('appraisal_cycles.id'), nullable=False),
        sa.Column('line_id', sa.String(36), sa.ForeignKey('role_kpa_targets.id'), nullable=False),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('employee_kpa_plans.id'), nullable=False),
        sa.Column('original_target', sa.String(200), nullable=False),
        sa.Column('original_weightage', sa.Numeric(6, 2), nullable=False),
        sa.Column('revised_target', sa.String(200), nullable=False),
        sa.Column('revised_weightage', sa.Numeric(6, 2)),
        sa.Column('effective_from', sa.Date(), nullable=False),
        sa.Column('effective_to', sa.Date()),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('status', sa.String(30), nullable=False, server_default='Pending Recommendation'),
        sa.Column('recommended_by', sa.String(36)),
        sa.Column('recommended_at', sa.DateTime(timezone=True)),
        sa.Column('recommendation_remarks', sa.Text()),
        sa.Column('approved_by', sa.String(36)),
        sa.Column('approved_at', sa.DateTime(timezone=True)),
        sa.Column('decision_remarks', sa.Text()),
        sa.Column('approval_ref', sa.String(40)),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.CheckConstraint("status in ('Pending Recommendation','Recommended','Approved','Rejected','Withdrawn')", name='ck_ete_status'),
        sa.CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='ck_ete_dates'),
    )
    op.create_table(
        'role_target_uploads',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('file_name', sa.String(240), nullable=False),
        sa.Column('total_rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('success_rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('error_rows', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('results', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.String(36)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        'role_target_audit',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('user_id', sa.String(36)),
        sa.Column('user_name', sa.String(160), nullable=False),
        sa.Column('user_role', sa.String(200), nullable=False, server_default=''),
        sa.Column('action', sa.String(60), nullable=False),
        sa.Column('entity', sa.String(30), nullable=False),
        sa.Column('entity_id', sa.String(36)),
        sa.Column('line_id', sa.String(36)),
        sa.Column('employee_id', sa.String(36)),
        sa.Column('old_value', sa.JSON()),
        sa.Column('new_value', sa.JSON()),
        sa.Column('reason', sa.Text()),
        sa.Column('approval_ref', sa.String(40)),
    )
    op.create_index('ix_rta_org_time', 'role_target_audit', ['organization_id', 'at'])
    op.create_index('ix_role_target_audit_line_id', 'role_target_audit', ['line_id'])
    op.create_index('ix_role_target_audit_employee_id', 'role_target_audit', ['employee_id'])
    conn = op.get_bind()
    existing = {r[0] for r in conn.execute(sa.text("SELECT code FROM permissions WHERE code LIKE 'targets.rkt.%'"))}
    for code in CODES:
        if code not in existing:
            conn.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"), {"id": str(uuid.uuid4()), "code": code})


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code LIKE 'targets.rkt.%')"))
    conn.execute(sa.text("DELETE FROM permissions WHERE code LIKE 'targets.rkt.%'"))
    for table in ('role_target_audit', 'role_target_uploads', 'employee_target_exceptions', 'employee_role_targets',
                  'role_target_revisions', 'role_kpa_target_versions', 'role_kpa_targets'):
        op.drop_table(table)
