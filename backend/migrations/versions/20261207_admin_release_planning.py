"""Admin adds / releases projects as Ongoing with details to follow; planning access (CAPEX + S-Curve) per person."""
from alembic import op
import sqlalchemy as sa

revision = '20261207_admin_release_planning'
down_revision = '20261206_mm_indents'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('pm_projects', sa.Column('admin_released', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('pm_projects', sa.Column('released_by', sa.String(160)))
    op.add_column('pm_projects', sa.Column('released_at', sa.DateTime(timezone=True)))
    op.add_column('pm_projects', sa.Column('release_note', sa.Text()))
    op.create_table(
        'pm_planning_access',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id')),  # NULL = every project
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('granted_by', sa.String(36)),
        sa.Column('granted_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('revoked_by', sa.String(36)),
        sa.Column('revoked_at', sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table('pm_planning_access')
    for c in ('release_note', 'released_at', 'released_by', 'admin_released'):
        op.drop_column('pm_projects', c)
