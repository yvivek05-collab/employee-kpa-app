"""Add hierarchy indentation to Appendix-2 activities."""
from alembic import op
import sqlalchemy as sa

revision = "20261221_appendix_tree"
down_revision = "20261220_scurve_future"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("pm_appendix_activities", sa.Column("indent_level", sa.Integer(), nullable=False, server_default="0"))
    op.create_check_constraint("ck_pm_appendix_indent_level", "pm_appendix_activities", "indent_level BETWEEN 0 AND 5")

def downgrade():
    op.drop_constraint("ck_pm_appendix_indent_level", "pm_appendix_activities", type_="check")
    op.drop_column("pm_appendix_activities", "indent_level")
