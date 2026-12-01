"""Company department choices used by application selectors."""
from sqlalchemy import select
from app.models import OrganizationNode


def department_choices(db, organization_id):
    rows = db.execute(select(OrganizationNode.id, OrganizationNode.name).where(
        OrganizationNode.organization_id == organization_id,
        OrganizationNode.kind == "department",
    ).order_by(OrganizationNode.name, OrganizationNode.id))
    return [{"id": row.id, "name": row.name} for row in rows]
