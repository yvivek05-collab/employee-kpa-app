"""Store Appendix-2 month numbering per project."""
from alembic import op
import sqlalchemy as sa

revision = "20261219_month_origin"
down_revision = "20261218_bom_optional_cost"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("pm_projects", sa.Column("appendix_month_origin", sa.Integer(), nullable=False, server_default="1"))
    op.create_check_constraint("ck_pm_appendix_month_origin", "pm_projects", "appendix_month_origin IN (0, 1)")

def downgrade():
    op.drop_constraint("ck_pm_appendix_month_origin", "pm_projects", type_="check")
    op.drop_column("pm_projects", "appendix_month_origin")
