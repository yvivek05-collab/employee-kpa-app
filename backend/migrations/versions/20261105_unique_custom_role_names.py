"""Reject custom role names that differ only by case or surrounding spaces."""
from alembic import op

revision = '20261105_unique_roles'
down_revision = '20261105_custom_role_delete'
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('CREATE UNIQUE INDEX uq_custom_role_normalized_name ON roles (organization_id, lower(btrim(name))) WHERE organization_id IS NOT NULL')


def downgrade():
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('DROP INDEX uq_custom_role_normalized_name')
