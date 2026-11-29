"""Preserve S-curve allocations beyond the plan financial year."""
from alembic import op
import sqlalchemy as sa

revision = "20261220_scurve_future"
down_revision = "20261219_month_origin"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("pm_plan_activities", sa.Column("future_months", sa.JSON(), nullable=False, server_default="{}"))

def downgrade():
    op.drop_column("pm_plan_activities", "future_months")
