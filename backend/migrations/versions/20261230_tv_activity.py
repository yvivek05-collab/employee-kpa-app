"""Add configurable Display Unit activity duration."""
from alembic import op
import sqlalchemy as sa

revision = "20261230_tv_activity"
down_revision = "20261229_plant_windows"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("pm_settings", sa.Column("tv_activity_seconds", sa.Integer(), server_default="5", nullable=False))

def downgrade():
    op.drop_column("pm_settings", "tv_activity_seconds")
