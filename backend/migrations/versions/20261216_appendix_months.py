"""Store Appendix-2 schedule month numbers."""
from alembic import op
import sqlalchemy as sa

revision = "20261216_appendix_months"
down_revision = "20261215_kpa_no_trace"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("pm_appendix_activities", sa.Column("start_month", sa.Integer(), nullable=True))
    op.add_column("pm_appendix_activities", sa.Column("finish_month", sa.Integer(), nullable=True))

def downgrade():
    op.drop_column("pm_appendix_activities", "finish_month")
    op.drop_column("pm_appendix_activities", "start_month")
