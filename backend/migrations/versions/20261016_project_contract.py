"""Contract dates, scheduling and cost fields for Project Master."""
from alembic import op
import sqlalchemy as sa
revision='20261016_project_contract'
down_revision='20261016_hierarchy_remarks'
branch_labels=None
depends_on=None
def upgrade():
    for name,kind in [('loa_date',sa.Date()),('schedule_count',sa.Integer()),('schedule_unit',sa.String(10)),('eot_finish_date',sa.Date()),('base_value',sa.Numeric(18,2)),('input_tax',sa.Numeric(18,2))]:
        op.add_column('projects',sa.Column(name,kind,nullable=True))
def downgrade():
    for name in ['input_tax','base_value','eot_finish_date','schedule_unit','schedule_count','loa_date']:
        op.drop_column('projects',name)
