"""Add billing schedule template fields without changing existing milestones."""
from alembic import op
import sqlalchemy as sa

revision = "20270103_billing_template"
down_revision = "20270102_digital_display_user"
branch_labels = None
depends_on = None


def upgrade():
    for column in (
        sa.Column("billing_code", sa.String(100)), sa.Column("description", sa.Text()),
        sa.Column("uom", sa.String(40)), sa.Column("total_budget", sa.Numeric(20, 2)),
        sa.Column("quantity", sa.Numeric(18, 4)), sa.Column("unit_rate", sa.Numeric(20, 2)),
        sa.Column("line_value", sa.Numeric(20, 2)),
        sa.Column("indent_level", sa.Integer(), nullable=False, server_default="0"),
    ):
        op.add_column("pm_billing_milestones", column)


def downgrade():
    # Billing entries must not be discarded when rolling back application code.
    pass
