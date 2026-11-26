import os
from sqlalchemy import select
from app.db.session import SessionLocal
from app.models import Organization, User, Role, Permission, RolePermission, UserRole
from app.core.security import hash_password

PERMISSIONS = [
    "organization.view",
    "organization.create",
    "organization.edit",
    "employee.view",
    "employee.create",
    "employee.edit",
    "employee.delete",
    "cycle.view",
    "cycle.manage",
    "admin.users",
    "audit.view",
    "performance.manage",
    "project.close",
]
ROLE_PERMISSIONS = {
    "System Administrator": PERMISSIONS,
    "HR/KPA Administrator": [p for p in PERMISSIONS if p not in ("organization.create", "performance.manage", "project.close")],
    "Employee": ["organization.view", "employee.view", "cycle.view"],
    "Reviewing Officer": ["organization.view", "employee.view", "cycle.view"],
    "Department Administrator": ["organization.view", "employee.view", "cycle.view"],
    "Auditor": ["organization.view", "employee.view", "cycle.view", "audit.view"],
    "Read Only": ["organization.view", "employee.view", "cycle.view"],
}


def seed(db, email, password="admin123"):
    org = db.scalar(select(Organization).where(Organization.code == "DEMO"))
    if not org:
        org = Organization(code="DEMO", name="Demo Organization")
        db.add(org)
        db.flush()
    permissions = {}
    for code in PERMISSIONS:
        permission = db.scalar(select(Permission).where(Permission.code == code))
        if not permission:
            permission = Permission(code=code)
            db.add(permission)
            db.flush()
        permissions[code] = permission
    roles = {}
    from app.services.performance_seed import builtin_roles_wanted
    for name, codes in ROLE_PERMISSIONS.items():
        # Only "System Administrator" is built in (it backs Company Admin accounts); every other
        # role is created in Users & Roles (2026-11-20). Tests opt in to the old sample roles.
        if name != "System Administrator" and not builtin_roles_wanted():
            continue
        role = db.scalar(select(Role).where(Role.name == name))
        if not role:
            role = Role(name=name)
            db.add(role)
            db.flush()
            for code in codes:
                db.add(
                    RolePermission(role_id=role.id, permission_id=permissions[code].id)
                )
        roles[name] = role
    user = db.scalar(select(User).where(User.email == email.lower()))
    if not user:
        user = User(
            email=email.lower(),
            full_name="System Administrator",
            organization_id=org.id,
            password_hash=__import__("app.core.security", fromlist=["hasher"]).hasher.hash(password) if password == "admin123" else hash_password(password),
        )
        db.add(user)
        db.flush()
        db.add(
            UserRole(
                user_id=user.id,
                role_id=roles["System Administrator"].id,
                scope="organization",
            )
        )
    from app.services.performance_seed import initialize
    initialize(db)
    db.commit()
    return user


if __name__ == "__main__":
    # No fallback password: a deployment must never be seeded with a well-known one.
    email, password = os.environ.get("SEED_ADMIN_EMAIL"), os.environ.get(
        "SEED_ADMIN_PASSWORD"
    )
    if not email or not password:
        raise SystemExit("Set SEED_ADMIN_EMAIL and SEED_ADMIN_PASSWORD before seeding")
    with SessionLocal() as db:
        seed(db, email, password)
    print("Foundation seed complete. Existing credentials were not changed.")
