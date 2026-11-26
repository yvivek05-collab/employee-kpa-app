"""Super Admin flag on users, and customisable portal branding (name and logo)."""
from alembic import op
import sqlalchemy as sa

revision = '20261113b_super_admin_branding'
down_revision = '20261113_portal_inauguration'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('is_super_admin', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'portal_branding',
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), primary_key=True),
        sa.Column('organization_name', sa.String(120), nullable=True),
        sa.Column('short_name', sa.String(60), nullable=True),
        sa.Column('application_name', sa.String(120), nullable=True),
        sa.Column('logo', sa.LargeBinary(), nullable=True),
        sa.Column('logo_media_type', sa.String(40), nullable=True),
        sa.Column('updated_by', sa.String(36), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_table('portal_branding')
    op.drop_column('users', 'is_super_admin')
