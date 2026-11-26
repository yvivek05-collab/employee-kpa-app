"""Project Finance: CAPEX actuals by Finance, two Capital Spares lines (2026-11-20)."""
from alembic import op
import sqlalchemy as sa

revision = '20261211_project_finance'
down_revision = '20261210_monitor_selection'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'fin_capital_spares',
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), primary_key=True),
        sa.Column('fy', sa.String(7), primary_key=True),
        sa.Column('slot', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('months', sa.JSON(), nullable=False),
        sa.Column('updated_by', sa.String(160)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table('fin_capital_spares')
