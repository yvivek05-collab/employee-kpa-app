"""Allow administrators to control dashboard and report visibility per account."""
from alembic import op
import sqlalchemy as sa

revision = '20261108_user_page_visibility'
down_revision = '20261106_project_lifecycle_spoc'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('users', sa.Column('show_dashboard', sa.Boolean(), server_default=sa.true(), nullable=False))
    op.add_column('users', sa.Column('show_reports', sa.Boolean(), server_default=sa.true(), nullable=False))

def downgrade():
    op.drop_column('users', 'show_reports')
    op.drop_column('users', 'show_dashboard')
