"""Repair monitoring records for projects already completed in Project Master."""
from alembic import op

revision = "20261228_sync_completion"
down_revision = "20261227_display_unit"
branch_labels = None
depends_on = None


def upgrade():
    # Stage 6 is Completed. Retain later commissioning and archive stages.
    op.execute("""
        UPDATE pm_projects SET
            stage = CASE WHEN stage < 6 THEN 6 ELSE stage END,
            completed_on = projects.actual_completion_date,
            progress = 100
        FROM projects
        WHERE projects.id = pm_projects.project_id
          AND projects.organization_id = pm_projects.organization_id
          AND NOT pm_projects.dropped
          AND projects.actual_completion_date IS NOT NULL
          AND (stage < 6 OR completed_on IS NULL OR completed_on <> projects.actual_completion_date
               OR progress IS NULL OR progress <> 100)
    """)


def downgrade():
    # The actual completion date remains authoritative after a downgrade.
    pass
