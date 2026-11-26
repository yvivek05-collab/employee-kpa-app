"""Project-wise A/T: link an A/T record to a Project List project and capture the approved schedule
(months / weeks). Issuing the A/T then moves the project into Project Monitoring → Ongoing."""
from alembic import op
import sqlalchemy as sa

revision = '20261129_mm_project_link'
down_revision = '20261128_mm_at_register'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('mm_at_records', sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id')))
    op.add_column('mm_at_records', sa.Column('schedule_count', sa.Integer()))
    op.add_column('mm_at_records', sa.Column('schedule_unit', sa.String(6)))
    op.create_index('ix_mm_at_records_project_id', 'mm_at_records', ['project_id'])
    op.create_check_constraint('ck_mm_at_schedule_unit', 'mm_at_records', "schedule_unit IS NULL OR schedule_unit IN ('Month','Week')")


def downgrade():
    op.drop_constraint('ck_mm_at_schedule_unit', 'mm_at_records', type_='check')
    op.drop_index('ix_mm_at_records_project_id', 'mm_at_records')
    for c in ('schedule_unit', 'schedule_count', 'project_id'):
        op.drop_column('mm_at_records', c)
