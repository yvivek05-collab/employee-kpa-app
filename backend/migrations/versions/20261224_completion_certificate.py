"""Allow completion certificates in project document storage."""
from alembic import op

revision = "20261224_completion_certificate"
down_revision = "20261223_registration_itc"
branch_labels = None
depends_on = None


def set_kinds(expression):
    with op.batch_alter_table("pm_project_documents") as table:
        table.drop_constraint("ck_pm_project_documents_kind", type_="check")
        table.create_check_constraint("ck_pm_project_documents_kind", expression)


def upgrade():
    set_kinds("kind IN ('loa','effective','completion')")


def downgrade():
    set_kinds("kind IN ('loa','effective')")
