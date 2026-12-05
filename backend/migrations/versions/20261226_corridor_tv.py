"""Store corridor display pages per organization."""
from alembic import op
import sqlalchemy as sa

revision = "20261226_corridor_tv"
down_revision = "20261225_mm_tender_modes"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pm_settings", sa.Column("corridor_pages", sa.JSON()))


def downgrade():
    op.drop_column("pm_settings", "corridor_pages")
