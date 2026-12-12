"""Allow administrators to opt in to Plant Level AMR execution windows."""
from alembic import op
import sqlalchemy as sa

revision = "20261229_plant_windows"
down_revision = "20261228_sync_completion"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("plant_contracts_enabled", "plant_dpr_enabled", "plant_scurve_enabled"):
        op.add_column("pm_settings", sa.Column(name, sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    for name in ("plant_scurve_enabled", "plant_dpr_enabled", "plant_contracts_enabled"):
        op.drop_column("pm_settings", name)
