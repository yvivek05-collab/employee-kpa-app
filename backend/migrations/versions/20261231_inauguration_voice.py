"""Store inauguration voice settings."""
from alembic import op
import sqlalchemy as sa

revision = "20261231_inauguration_voice"
down_revision = "20261230_tv_activity"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("portal_inaugurations", sa.Column("voice_settings", sa.JSON(), nullable=True))

def downgrade():
    op.drop_column("portal_inaugurations", "voice_settings")
