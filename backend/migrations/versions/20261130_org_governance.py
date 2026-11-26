"""Organisation governance (2026-11-17):

* reporting_change_logs, authority_changes (append-only logs)
* structure_approvers (alternate Structure Approvers; Department Heads approve by default)
* annual_kpa_targets (+ history, documents): one annual target per employee, FY and KPA line
* The built-in roles "Reporting Officer" and "Structure Approver" are removed from role
  assignment. Reporting officers now come only from the Organisation Structure (their review
  rights follow from having direct reports). Holders of "Structure Approver" become alternate
  Structure Approvers, so nobody loses the authority they had. Every removal is logged.
"""
import uuid
from datetime import datetime, timezone
from alembic import op
import sqlalchemy as sa

revision = '20261130_org_governance'
down_revision = '20261129_mm_project_link'
branch_labels = None
depends_on = None

REMOVED_ROLES = ('Reporting Officer', 'Structure Approver')


def _id():
    return sa.Column('id', sa.String(36), primary_key=True)


def _tracked():
    return [sa.Column('created_at', sa.DateTime(timezone=True)), sa.Column('updated_at', sa.DateTime(timezone=True)),
            sa.Column('created_by', sa.String(36)), sa.Column('updated_by', sa.String(36))]


def upgrade():
    op.create_table(
        'reporting_change_logs', _id(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('structure_id', sa.String(36), sa.ForeignKey('organization_structure_versions.id')),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False, index=True),
        sa.Column('old_manager_id', sa.String(36), sa.ForeignKey('employees.id')),
        sa.Column('new_manager_id', sa.String(36), sa.ForeignKey('employees.id')),
        sa.Column('old_secondary_id', sa.String(36), sa.ForeignKey('employees.id')),
        sa.Column('new_secondary_id', sa.String(36), sa.ForeignKey('employees.id')),
        sa.Column('area_of_responsibility', sa.Text()),
        sa.Column('effective_date', sa.Date()),
        sa.Column('reason', sa.Text()),
        sa.Column('source', sa.String(30), nullable=False),
        sa.Column('changed_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        'authority_changes', _id(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('subject_user_id', sa.String(36), sa.ForeignKey('users.id')),
        sa.Column('subject_employee_id', sa.String(36), sa.ForeignKey('employees.id')),
        sa.Column('kind', sa.String(40), nullable=False),
        sa.Column('old_value', sa.Text()), sa.Column('new_value', sa.Text()), sa.Column('reason', sa.Text()),
        sa.Column('changed_by', sa.String(36), sa.ForeignKey('users.id')),
        sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False, index=True),
    )
    op.create_table(
        'structure_approvers', _id(), *_tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False),
        sa.Column('reason', sa.Text()),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('revoked_at', sa.DateTime(timezone=True)), sa.Column('revoked_by', sa.String(36)),
    )
    op.create_table(
        'annual_kpa_targets', _id(), *_tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False, index=True),
        sa.Column('cycle_id', sa.String(36), sa.ForeignKey('appraisal_cycles.id'), nullable=False, index=True),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('employee_kpa_plans.id'), nullable=False),
        sa.Column('kpa_id', sa.String(36), sa.ForeignKey('kpa_definitions.id'), nullable=False),
        sa.Column('target', sa.Text()), sa.Column('remarks', sa.Text()),
        sa.Column('status', sa.String(20), nullable=False, server_default='Draft'),
        sa.Column('return_reason', sa.Text()),
        sa.Column('submitted_by', sa.String(36)), sa.Column('submitted_at', sa.DateTime(timezone=True)),
        sa.Column('decided_by', sa.String(36)), sa.Column('decided_at', sa.DateTime(timezone=True)),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('employee_id', 'cycle_id', 'plan_id', name='uq_annual_target_employee_cycle_plan'),
        sa.CheckConstraint("status in ('Draft','Submitted','Approved','Returned')", name='ck_annual_target_status'),
    )
    op.create_table(
        'annual_kpa_target_history', _id(),
        sa.Column('target_id', sa.String(36), sa.ForeignKey('annual_kpa_targets.id'), nullable=False, index=True),
        sa.Column('action', sa.String(30), nullable=False),
        sa.Column('old', sa.JSON()), sa.Column('new', sa.JSON()), sa.Column('reason', sa.Text()),
        sa.Column('actor_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        'annual_kpa_target_documents', _id(), *_tracked(),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('target_id', sa.String(36), sa.ForeignKey('annual_kpa_targets.id'), nullable=False, index=True),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False),
        sa.Column('file_name', sa.String(240), nullable=False),
        sa.Column('media_type', sa.String(100), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('storage_path', sa.String(300)),
        sa.Column('stored_bytes', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('scan_status', sa.String(20), nullable=False, server_default='not_scanned'),
        sa.Column('deleted_at', sa.DateTime(timezone=True)), sa.Column('deleted_by', sa.String(36)),
    )

    # ---- remove the two built-in roles from role assignment, keeping every authority
    bind = op.get_bind()
    now = datetime.now(timezone.utc)
    roles = bind.execute(sa.text("SELECT id, name FROM roles WHERE name IN :names").bindparams(
        sa.bindparam('names', expanding=True)), {'names': list(REMOVED_ROLES)}).all()
    for role_id, role_name in roles:
        grants = bind.execute(sa.text(
            "SELECT ur.id, ur.user_id, ur.scope, u.organization_id, u.employee_id FROM user_roles ur "
            "JOIN users u ON u.id = ur.user_id WHERE ur.role_id = :r"), {'r': role_id}).all()
        for grant_id, user_id, scope, org_id, employee_id in grants:
            if role_name == 'Structure Approver' and employee_id:
                bind.execute(sa.text(
                    "INSERT INTO structure_approvers (id, organization_id, employee_id, reason, is_active, created_at, updated_at) "
                    "VALUES (:id, :o, :e, :reason, true, :t, :t)"),
                    {'id': str(uuid.uuid4()), 'o': org_id, 'e': employee_id, 't': now,
                     'reason': 'Carried over from the removed "Structure Approver" role'})
                bind.execute(sa.text(
                    "INSERT INTO authority_changes (id, organization_id, subject_user_id, subject_employee_id, kind, old_value, new_value, reason, changed_at) "
                    "VALUES (:id, :o, :u, :e, 'structure_approver_assigned', NULL, 'Alternate Structure Approver', :reason, :t)"),
                    {'id': str(uuid.uuid4()), 'o': org_id, 'u': user_id, 'e': employee_id, 't': now,
                     'reason': 'System change: the Structure Approver role was replaced by Structure Approver authority'})
            bind.execute(sa.text(
                "INSERT INTO authority_changes (id, organization_id, subject_user_id, subject_employee_id, kind, old_value, new_value, reason, changed_at) "
                "VALUES (:id, :o, :u, :e, 'role_removed', :old, NULL, :reason, :t)"),
                {'id': str(uuid.uuid4()), 'o': org_id, 'u': user_id, 'e': employee_id, 't': now,
                 'old': f'{role_name} ({scope})',
                 'reason': 'System change: reporting officers come from the Organisation Structure' if role_name == 'Reporting Officer'
                 else 'System change: structure approval is held by Department Heads and alternate approvers'})
            bind.execute(sa.text("DELETE FROM user_roles WHERE id = :g"), {'g': grant_id})
        bind.execute(sa.text("DELETE FROM role_permissions WHERE role_id = :r"), {'r': role_id})
        bind.execute(sa.text("DELETE FROM roles WHERE id = :r AND NOT EXISTS (SELECT 1 FROM user_roles WHERE role_id = :r)"), {'r': role_id})


def downgrade():
    for t in ('annual_kpa_target_documents', 'annual_kpa_target_history', 'annual_kpa_targets',
              'structure_approvers', 'authority_changes', 'reporting_change_logs'):
        op.drop_table(t)
