from sqlalchemy import select
from app.models import (
    Organization,
    Role,
    Permission,
    RolePermission,
    MeasurementUnit,
    ProjectStatus,
    ProjectCategory,
)

UNITS = [
    ("NOS", "Nos.", "Number", "Sum"),
    ("PERCENT", "%", "Number", "Average"),
    ("TEXT", "Text", "Text", "Latest"),
    ("DATE", "Date", "Date", "Latest"),
    ("DAYS", "Days", "Number", "Sum"),
    ("HOURS", "Hours", "Number", "Sum"),
    ("INR", "INR", "Number", "Sum"),
    ("INR_CRORE", "INR Crore", "Number", "Sum"),
    ("YES_NO", "Yes / No", "Yes/No", "Latest"),
    ("RATING", "Rating", "Number", "Average"),
]


def builtin_roles_wanted():
    """Built-in sample roles (Employee, Project Manager, Super Admin, ...) are no longer created
    (2026-11-20); the automated tests still use them and set KPA_SEED_BUILTIN_ROLES=1."""
    import os
    return os.environ.get("KPA_SEED_BUILTIN_ROLES") == "1"


def initialize(db):
    role = db.scalar(select(Role).where(Role.name == "System Administrator"))
    for code in ["performance.manage", "project.close", "performance.view", "performance.approve", "project.actual", "structure.approve"]:
        permission = db.scalar(select(Permission).where(Permission.code == code))
        if not permission:
            permission = Permission(code=code)
            db.add(permission)
            db.flush()
        if role and not db.get(RolePermission, (role.id, permission.id)):
            db.add(RolePermission(role_id=role.id, permission_id=permission.id))
    role_permissions = {
        "Super Admin": ["performance.manage", "performance.view", "performance.approve", "project.actual", "project.close", "employee.view", "employee.create", "employee.edit", "employee.delete", "organization.view", "organization.create", "organization.edit", "cycle.view", "cycle.manage", "admin.users", "audit.view", "structure.approve"],
        "Department Admin": ["performance.manage", "performance.view", "employee.view", "employee.create", "employee.edit", "organization.view", "cycle.view", "cycle.manage"],
        "Department Head": ["performance.view", "performance.approve", "employee.view"],
        "Section Head": ["performance.view", "performance.approve", "employee.view"],
        "Project Manager": ["performance.view", "project.actual", "employee.view"],
        "Viewer / Auditor": ["performance.view", "employee.view"],
        # No "Reporting Officer" or "Structure Approver" roles (removed 2026-11-17): reporting
        # officers come from the Organisation Structure (core.permissions derived scopes) and
        # structure approval is held by Department Heads and alternate approvers
        # (services.structure.can_approve).
    }
    for name, codes in (role_permissions.items() if builtin_roles_wanted() else ()):
        security_role = db.scalar(select(Role).where(Role.name == name))
        if not security_role:
            security_role = Role(name=name); db.add(security_role); db.flush()
        for code in codes:
            permission=db.scalar(select(Permission).where(Permission.code==code))
            if not permission:
                permission=Permission(code=code); db.add(permission); db.flush()
            if not db.get(RolePermission,(security_role.id,permission.id)):
                db.add(RolePermission(role_id=security_role.id,permission_id=permission.id))
    for org in db.scalars(select(Organization)):
        for code, name, value_type, aggregation in UNITS:
            if not db.scalar(
                select(MeasurementUnit).where(
                    MeasurementUnit.organization_id == org.id,
                    MeasurementUnit.code == code,
                )
            ):
                db.add(
                    MeasurementUnit(
                        organization_id=org.id,
                        code=code,
                        name=name,
                        value_type=value_type,
                        aggregation=aggregation,
                    )
                )
        for model, values in [
            (
                ProjectStatus,
                [
                    ("PLANNED", "Planned"),
                    ("ACTIVE", "Active"),
                    ("COMPLETED", "Completed"),
                    ("CLOSED", "Closed"),
                ],
            ),
            # No built-in project roles: roles are created in Users & Roles and mirrored
            # by services.projects.user_roles.
            (
                ProjectCategory,
                [
                    ("GENERAL", "General"),
                    ("CAPITAL", "Capital"),
                    ("OPERATIONS", "Operations"),
                ],
            ),
        ]:
            for code, name in values:
                if not db.scalar(
                    select(model).where(
                        model.organization_id == org.id, model.code == code
                    )
                ):
                    data = {"organization_id": org.id, "code": code, "name": name}
                    if model == ProjectStatus:
                        data["is_closed"] = code in ("CLOSED", "COMPLETED")
                    db.add(model(**data))
    db.flush()
    # A brand-new installation gets its organisation here, after the migrations ran.
    from app.services.owner import ensure_owner
    ensure_owner(db)
