"""DARPAN department metadata on KPA definitions."""
from alembic import op
import sqlalchemy as sa
revision = '20261015_kpa_library'
down_revision = '20261015_hierarchy_aor'
branch_labels = None
depends_on = None
def upgrade():
    op.add_column('kpa_definitions', sa.Column('darpan_dept_code', sa.String(40)))
    op.add_column('kpa_definitions', sa.Column('darpan_dept_name', sa.String(160)))
def downgrade():
    op.drop_column('kpa_definitions', 'darpan_dept_name')
    op.drop_column('kpa_definitions', 'darpan_dept_code')
