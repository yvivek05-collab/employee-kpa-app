"""Add registration tender mode and organization tender-mode options."""
from alembic import op
import sqlalchemy as sa

revision = "20261225_mm_tender_modes"
down_revision = "20261224_completion_certificate"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("mm_projects", sa.Column("tender_mode", sa.String(30)))
    op.add_column("mm_settings", sa.Column("tender_modes", sa.JSON()))


def downgrade():
    op.drop_column("mm_settings", "tender_modes")
    op.drop_column("mm_projects", "tender_mode")
