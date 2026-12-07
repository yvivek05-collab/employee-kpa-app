"""Add per-account Display Unit nomination."""
from alembic import op
import sqlalchemy as sa

revision = "20261227_display_unit"
down_revision = "20261226_corridor_tv"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("display_unit", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("users", "display_unit")
