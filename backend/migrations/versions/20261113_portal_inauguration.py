"""Portal inauguration: the user an administrator picks to inaugurate the portal on sign-in."""
from alembic import op
import sqlalchemy as sa

revision = '20261113_portal_inauguration'
down_revision = '20261112_project_wise_kpa'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'portal_inaugurations',
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('selected_by', sa.String(36), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('selected_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('inaugurated_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_table('portal_inaugurations')
