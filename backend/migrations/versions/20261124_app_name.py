"""The suite's name: "Integrated Project Management & Performance".

Companies that still show one of the old default names get the new one; a name a company
chose itself is kept."""
from alembic import op

revision = '20261124_app_name'
down_revision = '20261123_monitoring_execution'
branch_labels = None
depends_on = None

NEW = "Integrated Project Management & Performance"
OLD = ("Employee KPA Management", "Performance Management System")


def upgrade():
    op.execute(
        "UPDATE portal_branding SET application_name = '" + NEW.replace("'", "''") + "' "
        "WHERE application_name IN ('" + "','".join(OLD) + "')"
    )


def downgrade():
    op.execute("UPDATE portal_branding SET application_name = 'Employee KPA Management' WHERE application_name = '"
               + NEW.replace("'", "''") + "'")
