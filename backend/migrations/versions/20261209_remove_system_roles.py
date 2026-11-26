"""Remove the built-in (system-created) roles (2026-11-20).

* "Project Manager" becomes a custom role of the company (same id, so its grants, KPA links and
  project assignments keep working).
* Any other built-in role that someone still uses becomes a custom role the same way.
* Built-in roles nobody uses are deleted, with their permission links and unused SEC_ mirrors.
* "Super Admin" is deleted as a role; accounts that held it get the System Administrator grant.
* "System Administrator" stays: it backs the Company Admin accounts managed by the Super Admin.
  It is hidden from every role list in the app.
If several companies use one built-in role, each company gets its own copy.
"""
import uuid
from alembic import op
import sqlalchemy as sa

revision = '20261209_remove_system_roles'
down_revision = '20261208_kpa_complete_delete'
branch_labels = None
depends_on = None

KEEP = 'System Administrator'
ALWAYS_CUSTOM = {'Project Manager'}
MIRRORS = ('business_roles', 'project_roles')


def upgrade():
    from app.services.kpa_purge import linked_rows, delete_linked
    conn = op.get_bind()
    q = lambda sql, **kw: conn.execute(sa.text(sql), kw)
    sysadmin = q("SELECT id FROM roles WHERE organization_id IS NULL AND name = :n", n=KEEP).scalar()
    orgs = [r[0] for r in q("SELECT id FROM organizations ORDER BY created_at")] if _has_col(conn, 'organizations', 'created_at') \
        else [r[0] for r in q("SELECT id FROM organizations")]

    for role_id, name in q("SELECT id, name FROM roles WHERE organization_id IS NULL").all():
        if role_id == sysadmin:
            continue
        holders = q("SELECT ur.id, ur.user_id, u.organization_id FROM user_roles ur JOIN users u ON u.id = ur.user_id "
                    "WHERE ur.role_id = :r", r=role_id).all()
        mirrors = []
        for table in MIRRORS:
            mirrors += [(table, mid, org) for mid, org in q(f"SELECT id, organization_id FROM {table} WHERE code = :c", c='SEC_' + role_id)]

        if name == 'Super Admin':
            for _, user_id, _ in holders:
                if sysadmin and not q("SELECT 1 FROM user_roles WHERE user_id = :u AND role_id = :r", u=user_id, r=sysadmin).first():
                    q("INSERT INTO user_roles (id, user_id, role_id, scope) VALUES (:i, :u, :r, 'organization')",
                      i=str(uuid.uuid4()), u=user_id, r=sysadmin)
            _delete(conn, delete_linked, role_id, [])
            continue

        used = {org for _, _, org in holders}
        unused_mirrors = []
        for table, mid, org in mirrors:
            linked = linked_rows(conn, {table: {mid}})[0]
            if any(t != table for t in linked):
                used.add(org)
            else:
                unused_mirrors.append((table, mid, org))
        if name in ALWAYS_CUSTOM and not used:
            used = {r[0] for r in q("SELECT DISTINCT organization_id FROM employees")} or set(orgs[:1])
        if not used:
            _delete(conn, delete_linked, role_id, unused_mirrors)
            continue

        ordered = [o for o in orgs if o in used]
        first, rest = ordered[0], ordered[1:]
        for org in rest:  # one copy per further company
            new_id = str(uuid.uuid4())
            q("INSERT INTO roles (id, name, organization_id) VALUES (:i, :n, :o)", i=new_id, n=_free_name(q, name, org), o=org)
            q("INSERT INTO role_permissions (role_id, permission_id) SELECT :n, permission_id FROM role_permissions WHERE role_id = :r",
              n=new_id, r=role_id)
            q("UPDATE user_roles SET role_id = :n WHERE role_id = :r AND user_id IN (SELECT id FROM users WHERE organization_id = :o)",
              n=new_id, r=role_id, o=org)
            for table in MIRRORS:
                q(f"UPDATE {table} SET code = :n WHERE code = :c AND organization_id = :o", n='SEC_' + new_id, c='SEC_' + role_id, o=org)
        q("UPDATE roles SET organization_id = :o, name = :n WHERE id = :r", o=first, n=_free_name(q, name, first), r=role_id)

    # No more "Demo": the company created by the installer as "Demo Organization" takes the name
    # set in Branding. Its internal code DEMO stays (the installer finds the company by it).
    for org_id, in q("SELECT id FROM organizations WHERE name = 'Demo Organization'").all():
        branded = q("SELECT organization_name FROM portal_branding WHERE organization_id = :o", o=org_id).scalar()
        if branded and 'demo' not in branded.lower():
            q("UPDATE organizations SET name = :n WHERE id = :o", n=branded.strip()[:160], o=org_id)


def _has_col(conn, table, column):
    return any(c['name'] == column for c in sa.inspect(conn).get_columns(table))


def _free_name(q, name, org):
    """The company may already have a custom role with this name."""
    candidate, n = name, 1
    while q("SELECT 1 FROM roles WHERE organization_id = :o AND lower(name) = lower(:n)", o=org, n=candidate).first():
        n += 1
        candidate = f"{name} ({n})"
    return candidate


def _delete(conn, delete_linked, role_id, mirrors):
    roots = {'roles': {role_id}}
    for table, mid, _ in mirrors:
        roots.setdefault(table, set()).add(mid)
    delete_linked(conn, roots)


def downgrade():
    pass  # removed roles are not recreated
