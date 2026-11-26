"""Optional area remarks on hierarchy entries."""
from alembic import op
import sqlalchemy as sa
revision = '20261016_hierarchy_remarks'
down_revision = '20261015_kpa_library'
branch_labels = None
depends_on = None
def upgrade():
    op.add_column('hierarchy_people', sa.Column('remarks',sa.Text(),nullable=True))
def downgrade():
    op.drop_column('hierarchy_people','remarks')
