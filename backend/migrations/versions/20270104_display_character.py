"""Add the optional TV greeting character configuration."""
from alembic import op
import sqlalchemy as sa

revision = "20270104_display_character"
down_revision = "20270103_billing_template"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("pm_settings", sa.Column("display_character", sa.JSON(), nullable=True))


def downgrade():
    # Keep the configured greeting if application code is rolled back.
    pass
