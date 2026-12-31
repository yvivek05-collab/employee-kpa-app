"""Verify existing names and saved cards receive the corrected spelling."""
import importlib.util
from pathlib import Path

import sqlalchemy as sa


def test_existing_plant_names_and_cards_are_corrected(monkeypatch):
    migration = Path(__file__).parents[1] / "migrations" / "versions" / "20270105_raurkela_spelling.py"
    spec = importlib.util.spec_from_file_location("raurkela_migration", migration)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    tables = {}
    for table_name, column_names in {
        "organizations": ["name"], "portal_branding": ["organization_name"],
        "organization_nodes": ["name"], "organization_node_versions": ["name"], "projects": ["name", "description"],
        "pm_projects": ["delay_reason"],
    }.items():
        tables[table_name] = sa.Table(table_name, metadata, sa.Column("id", sa.Integer, primary_key=True),
                                      *(sa.Column(name, sa.Text) for name in column_names))
    settings = sa.Table("pm_settings", metadata, sa.Column("organization_id", sa.String, primary_key=True), sa.Column("corridor_pages", sa.JSON))
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(tables["organizations"].insert(), [{"name":"Rourkela Steel Plant"}, {"name":"Other Company"}])
        connection.execute(tables["projects"].insert(), {"name":"Project at ROURKELA", "description":"Work at rourkela"})
        connection.execute(settings.insert(), {"organization_id":"one", "corridor_pages":[{"title":"Rourkela", "text":"Welcome to Rourkela", "portrait":"data:image/example"}]})
        monkeypatch.setattr(module.op, "get_bind", lambda: connection)
        module.upgrade()
        assert list(connection.execute(sa.select(tables["organizations"].c.name).order_by(tables["organizations"].c.id)).scalars()) == ["Raurkela Steel Plant", "Other Company"]
        project = connection.execute(sa.select(tables["projects"])).mappings().one()
        assert project["name"] == "Project at RAURKELA" and project["description"] == "Work at raurkela"
        card = connection.scalar(sa.select(settings.c.corridor_pages))[0]
        assert card == {"title":"Raurkela", "text":"Welcome to Raurkela", "portrait":"data:image/example"}
