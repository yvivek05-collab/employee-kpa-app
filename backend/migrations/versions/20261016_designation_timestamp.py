"""Track exact designation change timestamps."""
from alembic import op
import sqlalchemy as sa
revision='20261016_designation_timestamp'
down_revision='20261016_project_contract'
branch_labels=None
depends_on=None
def upgrade():
    op.add_column('employees',sa.Column('designation_changed_at',sa.DateTime(timezone=True),nullable=True))
def downgrade():
    op.drop_column('employees','designation_changed_at')
