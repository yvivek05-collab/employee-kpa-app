"""Project-wise KPAs: one employee KPA per assigned project, named "<KPA> (<Project>)"."""
from alembic import op
import sqlalchemy as sa

revision = '20261112_project_wise_kpa'
down_revision = '20261111_flag_default_passwords'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('kpa_definitions', sa.Column('project_wise', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column('kpa_definitions', 'project_wise')
