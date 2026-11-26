"""SaaS foundation: company status, plan, subscription, limits, module switches and
Company Admin controls; in-app notifications.

Existing companies keep working unchanged: status Active (or Suspended if they were
inactive), plan Premium, no expiry, no limits, every module and control enabled (NULL).
"""
from alembic import op
import sqlalchemy as sa

revision = '20261115_company_saas_foundation'
down_revision = '20261114_contract_type_accounts'
branch_labels = None
depends_on = None


def upgrade():
    add = lambda *a, **k: op.add_column('organizations', sa.Column(*a, **k))
    add('status', sa.String(20), nullable=False, server_default='Active')
    add('plan', sa.String(20), nullable=False, server_default='Premium')
    add('subscription_start', sa.Date(), nullable=True)
    add('subscription_end', sa.Date(), nullable=True)
    add('renewal_status', sa.String(20), nullable=False, server_default='Manual')
    add('grace_days', sa.Integer(), nullable=False, server_default='0')
    add('user_limit', sa.Integer(), nullable=True)
    add('storage_quota_mb', sa.Integer(), nullable=True)
    add('modules', sa.JSON(), nullable=True)
    add('admin_permissions', sa.JSON(), nullable=True)
    add('white_label', sa.Boolean(), nullable=False, server_default=sa.false())
    op.execute("UPDATE organizations SET status = 'Suspended' WHERE is_active = false")
    op.create_check_constraint('ck_organizations_status', 'organizations', "status in ('Active','Suspended','Archived')")
    op.create_check_constraint('ck_organizations_plan', 'organizations', "plan in ('Basic','Standard','Premium')")
    op.create_check_constraint('ck_organizations_user_limit', 'organizations', "user_limit IS NULL OR user_limit >= 0")
    op.create_check_constraint('ck_organizations_storage', 'organizations', "storage_quota_mb IS NULL OR storage_quota_mb >= 0")
    op.create_table(
        'notifications',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=True),
        sa.Column('audience', sa.String(20), nullable=False),
        sa.Column('kind', sa.String(60), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_notifications_org_time', 'notifications', ['organization_id', 'created_at'])


def downgrade():
    op.drop_index('ix_notifications_org_time', 'notifications')
    op.drop_table('notifications')
    for name in ['ck_organizations_storage', 'ck_organizations_user_limit', 'ck_organizations_plan', 'ck_organizations_status']:
        op.drop_constraint(name, 'organizations', type_='check')
    for column in ['white_label', 'admin_permissions', 'modules', 'storage_quota_mb', 'user_limit', 'grace_days',
                   'renewal_status', 'subscription_end', 'subscription_start', 'plan', 'status']:
        op.drop_column('organizations', column)
