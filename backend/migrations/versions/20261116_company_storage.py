"""Company storage control: block new uploads, alert levels and the last alert sent.
Existing companies: not blocked, default alerts (80/90/100 %), quota unchanged (unlimited)."""
from alembic import op
import sqlalchemy as sa

revision = '20261116_company_storage'
down_revision = '20261115_company_saas_foundation'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('organizations', sa.Column('storage_blocked', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('organizations', sa.Column('storage_alert_levels', sa.JSON(), nullable=True))
    op.add_column('organizations', sa.Column('storage_alert_level', sa.Integer(), nullable=False, server_default='0'))


def downgrade():
    for column in ['storage_alert_level', 'storage_alert_levels', 'storage_blocked']:
        op.drop_column('organizations', column)
