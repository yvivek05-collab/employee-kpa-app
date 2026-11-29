"""Allow fractional Appendix-2 schedule months."""
from alembic import op
import sqlalchemy as sa

revision = "20261217_fractional_months"
down_revision = "20261216_appendix_months"
branch_labels = None
depends_on = None

def upgrade():
    for name in ("start_month", "finish_month"):
        op.alter_column("pm_appendix_activities", name, existing_type=sa.Integer(), type_=sa.Numeric(7, 3), existing_nullable=True)

def downgrade():
    for name in ("start_month", "finish_month"):
        op.alter_column("pm_appendix_activities", name, existing_type=sa.Numeric(7, 3), type_=sa.Integer(), existing_nullable=True, postgresql_using=f"floor({name})::integer")
