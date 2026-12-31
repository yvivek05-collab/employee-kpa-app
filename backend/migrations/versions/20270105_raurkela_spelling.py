"""Correct the plant spelling in active names and saved display cards."""
from alembic import op
import sqlalchemy as sa

revision = "20270105_raurkela_spelling"
down_revision = "20270104_display_character"
branch_labels = None
depends_on = None


def _rename(column):
    return sa.func.replace(sa.func.replace(sa.func.replace(column, "Rourkela", "Raurkela"),
                                           "ROURKELA", "RAURKELA"), "rourkela", "raurkela")


def upgrade():
    connection = op.get_bind()
    # Rename user-visible live names; IDs, codes, attachments and audit history remain intact.
    for table_name, column_name in (("organizations", "name"), ("portal_branding", "organization_name"),
                                    ("organization_nodes", "name"), ("organization_node_versions", "name"), ("projects", "name"),
                                    ("projects", "description"), ("pm_projects", "delay_reason")):
        table = sa.table(table_name, sa.column(column_name, sa.Text()))
        column = table.c[column_name]
        connection.execute(table.update().where(sa.func.lower(column).like("%rourkela%"))
                           .values({column_name: _rename(column)}))

    # Cards are JSON, so replace text fields without changing images or other metadata.
    settings = sa.table("pm_settings", sa.column("organization_id", sa.String()), sa.column("corridor_pages", sa.JSON()))
    for organization_id, pages in connection.execute(sa.select(settings.c.organization_id, settings.c.corridor_pages)):
        if not isinstance(pages, list):
            continue
        updated = []
        for page in pages:
            if not isinstance(page, dict):
                updated.append(page)
                continue
            item = dict(page)
            for key in ("title", "text", "eventDepartment", "inauguratedBy"):
                if isinstance(item.get(key), str):
                    item[key] = item[key].replace("Rourkela", "Raurkela").replace("ROURKELA", "RAURKELA").replace("rourkela", "raurkela")
            updated.append(item)
        if updated != pages:
            connection.execute(settings.update().where(settings.c.organization_id == organization_id).values(corridor_pages=updated))


def downgrade():
    # Do not change later edits or pre-existing uses of the corrected spelling.
    pass
