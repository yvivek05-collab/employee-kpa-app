"""KPA Library: complete deletion (2026-11-20).

Until now a deleted KPA stayed in the database (inactive) and kept its code, so adding the code again
created "<code>-1". This removes every previously deleted KPA with all records linked to it, then gives
the "<code>-N" KPAs their original code back (only where that code belonged to a deleted KPA), and
updates the code shown on employee KPA lines. The audit log is untouched.
"""
import os
import re
from alembic import op
import sqlalchemy as sa

revision = '20261208_kpa_complete_delete'
down_revision = '20261207_admin_release_planning'
branch_labels = None
depends_on = None

SUFFIX = re.compile(r'^(.+)-(\d+)$')


def upgrade():
    from app.services.kpa_purge import purge
    conn = op.get_bind()
    deleted = conn.execute(sa.text('SELECT id, organization_id, code FROM kpa_definitions WHERE is_active = false')).all()
    if not deleted:
        return
    freed = {}
    for _, org, code in deleted:
        freed.setdefault(org, set()).add(code.casefold())
    try:
        from app.core.config import settings
        evidence_dir = settings().evidence_dir
    except Exception:
        evidence_dir = os.environ.get('EVIDENCE_DIR')
    purge(conn, [r[0] for r in deleted], evidence_dir)

    active = conn.execute(sa.text('SELECT id, organization_id, code FROM kpa_definitions')).all()
    used = {}
    for _, org, code in active:
        used.setdefault(org, set()).add(code.casefold())
    # Lowest number first, so "X-1" gets "X" back before "X-2".
    candidates = []
    for key, org, code in active:
        m = SUFFIX.match(code)
        if m and m.group(1).casefold() in freed.get(org, set()):
            candidates.append((org, m.group(1), int(m.group(2)), key, code))
    for org, base, _, key, code in sorted(candidates, key=lambda c: (c[0], c[1].casefold(), c[2])):
        if base.casefold() in used[org]:
            continue
        conn.execute(sa.text('UPDATE kpa_definitions SET code = :c WHERE id = :i'), {'c': base, 'i': key})
        conn.execute(sa.text('UPDATE employee_kpa_plans SET kpa_code = :c WHERE kpa_id = :i'), {'c': base, 'i': key})
        used[org].discard(code.casefold())
        used[org].add(base.casefold())


def downgrade():
    pass  # deleted records cannot be restored
