"""Store explicit ITC for MM project registration."""
from alembic import op
import sqlalchemy as sa

revision = "20261223_registration_itc"
down_revision = "20261222_employee_type"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("mm_projects", sa.Column("estimate_itc", sa.Numeric(18, 2), nullable=True))


def downgrade():
    op.drop_column("mm_projects", "estimate_itc")
