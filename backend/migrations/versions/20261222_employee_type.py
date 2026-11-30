"""Classify employees while preserving existing records."""
from alembic import op
import sqlalchemy as sa

revision = "20261222_employee_type"
down_revision = "20261221_appendix_tree"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("employees", sa.Column("employee_type", sa.String(24), nullable=False,
                                        server_default="Regular Employee"))


def downgrade():
    op.drop_column("employees", "employee_type")
