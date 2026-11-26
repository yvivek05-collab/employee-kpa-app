"""Project Monitoring: Admin selects Plant Level AMR projects (gross cost below 30 Cr) for monitoring (2026-11-20).

Projects already released earlier keep showing: every project whose contract effective date is saved, or that
Admin released, is marked selected, so nothing disappears from Project Monitoring on upgrade.
"""
from alembic import op
import sqlalchemy as sa

revision = '20261210_monitor_selection'
down_revision = '20261209_remove_system_roles'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('pm_projects', sa.Column('monitor_selected', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('pm_projects', sa.Column('selected_by', sa.String(160)))
    op.add_column('pm_projects', sa.Column('selected_at', sa.DateTime(timezone=True)))
    op.execute("""UPDATE pm_projects SET monitor_selected = true, selected_by = 'Upgrade 2026-11-20', selected_at = now()
                  WHERE admin_released OR project_id IN (SELECT id FROM projects WHERE start_date IS NOT NULL)""")


def downgrade():
    for c in ('selected_at', 'selected_by', 'monitor_selected'):
        op.drop_column('pm_projects', c)
