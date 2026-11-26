"""Add Project Master lifecycle stage and department SPOC."""
from alembic import op
import sqlalchemy as sa

revision = '20261106_project_lifecycle_spoc'
down_revision = '20261105_unique_roles'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('projects', sa.Column('lifecycle_status', sa.String(20), nullable=True))
    op.add_column('projects', sa.Column('spoc_id', sa.String(36), nullable=True))
    op.create_foreign_key('fk_projects_spoc', 'projects', 'employees', ['spoc_id'], ['id'])


def downgrade():
    op.drop_constraint('fk_projects_spoc', 'projects', type_='foreignkey')
    op.drop_column('projects', 'spoc_id')
    op.drop_column('projects', 'lifecycle_status')
