"""Complete KPA deletion (2026-11-20).

Deleting a KPA from the KPA Library removes the KPA and every record linked to it: role and project
links, employee KPA lines, monthly targets/actuals, workflow events, target revisions, annual and
role targets, their histories and uploaded evidence files. The audit log is not touched (it is
archived, never deleted). Because nothing is left behind, the KPA code is free to be used again.

The linked rows are found from the database's own foreign keys, so tables added later are covered.
Works on a plain SQLAlchemy Connection, so the one-time migration can use it too.
"""
from pathlib import Path
from sqlalchemy import inspect, text, bindparam

ROOT = "kpa_definitions"
NEVER = {"audit_logs"}


def _graph(conn):
    """referenced table -> [(referencing table, fk column, referenced column, column is nullable)]"""
    insp = inspect(conn)
    graph = {}
    for table in insp.get_table_names():
        nullable = {c["name"]: c.get("nullable", True) for c in insp.get_columns(table)}
        for fk in insp.get_foreign_keys(table):
            if len(fk["constrained_columns"]) != 1:
                continue
            col = fk["constrained_columns"][0]
            graph.setdefault(fk["referred_table"], []).append(
                (table, col, fk["referred_columns"][0], bool(nullable.get(col, True))))
    return graph, insp


def _select_ids(conn, table, column, values):
    stmt = text(f'SELECT id FROM "{table}" WHERE "{column}" IN :v').bindparams(bindparam("v", expanding=True))
    found = set()
    values = list(values)
    for i in range(0, len(values), 500):
        found.update(r[0] for r in conn.execute(stmt, {"v": values[i:i + 500]}))
    return found


def purge(conn, kpa_ids, evidence_dir=None):
    """Delete the KPAs and everything that references them. Returns ({table: count}, {table: ids})."""
    return delete_linked(conn, {ROOT: set(kpa_ids)}, evidence_dir)


def linked_rows(conn, roots, never=NEVER, nullify=False):
    """{table: ids} of the roots plus every row that references them, directly or indirectly.
    nullify: a reference through an optional (nullable) column is cleared instead of deleting the
    referencing row (e.g. a project whose manager is removed keeps the project). Those links are
    returned in the 4th value as (table, column, referenced table)."""
    graph, insp = _graph(conn)
    clears = []
    columns = {}

    def has_id(table):
        if table not in columns:
            columns[table] = {c["name"] for c in insp.get_columns(table)}
        return "id" in columns[table]

    rows = {t: set(ids) for t, ids in roots.items() if ids}
    for t in rows:
        has_id(t)
    queue = list(rows)
    while queue:
        parent = queue.pop(0)
        for child, fk_col, ref_col, nullable in graph.get(parent, []):
            if child in never or ref_col != "id" or not has_id(child):
                continue
            if nullify and nullable and child != parent:
                clears.append((child, fk_col, parent))
                continue
            new = _select_ids(conn, child, fk_col, rows[parent]) - rows.get(child, set())
            if not new:
                continue
            rows.setdefault(child, set()).update(new)
            queue.append(child)
    return rows, graph, columns, clears


def delete_linked(conn, roots, evidence_dir=None, never=NEVER, nullify=False):
    """Delete the root rows and everything linked to them. Returns ({table: count}, {table: ids})."""
    rows, graph, columns, clears = linked_rows(conn, roots, never, nullify)
    if not rows:
        return {}, {}
    for child, fk_col, parent in clears:  # optional links are cleared, the rows stay
        stmt = text(f'UPDATE "{child}" SET "{fk_col}" = NULL WHERE "{fk_col}" IN :v').bindparams(bindparam("v", expanding=True))
        ids = list(rows[parent])
        for i in range(0, len(ids), 500):
            conn.execute(stmt, {"v": ids[i:i + 500]})
    cleared = {(c, p) for c, _, p in clears}

    # Delete order: a table goes before every table it points to (Kahn's algorithm).
    points_to = {t: set() for t in rows}
    for parent in rows:
        for child, fk_col, _, _ in graph.get(parent, []):
            if child in rows and child != parent and (child, parent) not in cleared:
                points_to[child].add(parent)
    order, pending = [], dict(points_to)
    while pending:
        free = [t for t in pending if not any(t in pending[o] for o in pending if o != t)]
        if not free:  # a cycle between tables: fall back to any order
            free = list(pending)
        for t in sorted(free):
            order.append(t)
            pending.pop(t)

    # Files on disk (evidence, annual-target documents) go with their rows, after the rows are deleted.
    files = []
    for table, ids in rows.items():
        if "storage_path" not in columns.get(table, set()):
            continue
        stmt = text(f'SELECT storage_path FROM "{table}" WHERE id IN :v AND storage_path IS NOT NULL').bindparams(bindparam("v", expanding=True))
        ids = list(ids)
        for i in range(0, len(ids), 500):
            files.extend(p for p, in conn.execute(stmt, {"v": ids[i:i + 500]}))

    counts = {}
    # Self references (evidence -> previous version) are cleared first so any delete order works.
    for table, ids in rows.items():
        for child, fk_col, ref_col, _ in graph.get(table, []):
            if child == table:
                stmt = text(f'UPDATE "{table}" SET "{fk_col}" = NULL WHERE id IN :v').bindparams(bindparam("v", expanding=True))
                conn.execute(stmt, {"v": list(ids)})
    for table in order:
        ids = list(rows[table])
        # Link tables without an id column (e.g. role_permissions) are deleted by their key.
        for child, fk_col, ref_col, _ in graph.get(table, []):
            if child in never or ref_col != "id" or child in rows or "id" in columns.get(child, {"id"}):
                continue
            stmt = text(f'DELETE FROM "{child}" WHERE "{fk_col}" IN :v').bindparams(bindparam("v", expanding=True))
            for i in range(0, len(ids), 500):
                counts[child] = counts.get(child, 0) + (conn.execute(stmt, {"v": ids[i:i + 500]}).rowcount or 0)
        stmt = text(f'DELETE FROM "{table}" WHERE id IN :v').bindparams(bindparam("v", expanding=True))
        total = 0
        for i in range(0, len(ids), 500):
            total += conn.execute(stmt, {"v": ids[i:i + 500]}).rowcount or 0
        counts[table] = total
    if evidence_dir:
        base = Path(evidence_dir)
        for path in files:
            try:
                (base / path).unlink(missing_ok=True)
            except OSError:
                pass
    return counts, rows


# ------------------------------------------------------------------ no trace left (2026-11-28, user's decision)
# "In the KPA Library don't keep any thread of a deleted KPA anywhere": after the purge above, the records that
# mention the KPA without a foreign key are removed too — audit-log entries about the KPA or any of its deleted
# rows (the audit chain is re-sealed so verification still passes), the Role Target audit trail, KPA links of
# organisation-chart responsibilities and the rows of upload histories that name the KPA. Core tables only
# (no ORM), so the one-time migration can use it as well.
import hashlib as _hashlib
import sqlalchemy as sa

_audit = sa.table("audit_logs", sa.column("id", sa.String), sa.column("organization_id", sa.String),
                  sa.column("entity_id", sa.String), sa.column("old_value", sa.JSON), sa.column("new_value", sa.JSON),
                  sa.column("row_hash", sa.String), sa.column("chain_seq", sa.Integer), sa.column("chain_hash", sa.String))
_rta = sa.table("role_target_audit", sa.column("id", sa.String), sa.column("entity_id", sa.String), sa.column("line_id", sa.String),
                sa.column("old_value", sa.JSON), sa.column("new_value", sa.JSON))
_resp = sa.table("hierarchy_responsibilities", sa.column("id", sa.String), sa.column("kpa_ids", sa.JSON))
_batches = sa.table("upload_batches", sa.column("id", sa.String), sa.column("rows", sa.JSON), sa.column("decisions", sa.JSON))
_rtu = sa.table("role_target_uploads", sa.column("id", sa.String), sa.column("results", sa.JSON))
GENESIS = "0" * 64


def _chunks(values, size=500):
    values = list(values)
    for i in range(0, len(values), size):
        yield values[i:i + size]


def _json(value):
    import json
    return json.loads(value) if isinstance(value, str) else value


def _mentions(value, needles) -> bool:
    """True when a string anywhere in a JSON value equals one of the needles (KPA id or code)."""
    if isinstance(value, dict):
        return any(_mentions(v, needles) for v in value.values())
    if isinstance(value, list):
        return any(_mentions(v, needles) for v in value)
    return isinstance(value, (str, int)) and str(value).strip() in needles


def _text_like(column, needle):
    return sa.cast(column, sa.Text).like(f"%{needle}%")


def _has_table(conn, name):
    return sa.inspect(conn).has_table(name)


def reseal(conn, organization_id, from_seq):
    """Renumber and re-link the organisation's sealed audit entries from from_seq (after entries were removed)."""
    prev = conn.execute(sa.select(_audit.c.chain_hash).where(_audit.c.organization_id == organization_id,
                                                             _audit.c.chain_seq < from_seq)
                        .order_by(_audit.c.chain_seq.desc()).limit(1)).scalar()
    previous, seq = prev or GENESIS, from_seq - 1
    rows = conn.execute(sa.select(_audit.c.id, _audit.c.row_hash).where(_audit.c.organization_id == organization_id,
                                                                       _audit.c.chain_seq >= from_seq)
                        .order_by(_audit.c.chain_seq)).all()
    for rid, digest in rows:
        seq += 1
        previous = _hashlib.sha256((previous + (digest or "")).encode()).hexdigest()
        conn.execute(_audit.update().where(_audit.c.id == rid).values(chain_seq=seq, chain_hash=previous))
    return len(rows)


def scrub(conn, kpas, deleted_ids=()):
    """Remove every record that still names the deleted KPAs. kpas: [(id, code)]; deleted_ids: ids of every row
    the purge removed (KPA lines, targets, evidence ...). Returns {what: count}."""
    kpa_ids = {str(k) for k, _ in kpas if k}
    # Very short codes could match unrelated values, so a code is searched only from 3 characters on.
    codes = {str(c).strip() for _, c in kpas if c and len(str(c).strip()) >= 3}
    gone = set(map(str, deleted_ids)) | kpa_ids
    needles = kpa_ids | codes
    out = {}
    if not needles:
        return out
    if conn.dialect.name == "postgresql":  # lets the audit trigger accept these deletes / re-seal (this transaction only)
        conn.execute(sa.text("SELECT set_config('kpa.kpa_purge', 'on', true)"))
    try:
        return _scrub(conn, kpa_ids, gone, needles, out)
    finally:
        if conn.dialect.name == "postgresql":
            try:
                conn.execute(sa.text("SELECT set_config('kpa.kpa_purge', 'off', true)"))
            except Exception:  # transaction already failed: it is rolled back, the flag with it
                pass


def _scrub(conn, kpa_ids, gone, needles, out):
    # 1. Audit log: entries about the KPA or one of its deleted rows, or whose values carry the KPA id.
    found = {}
    for part in _chunks(gone):
        for rid, org, seq in conn.execute(sa.select(_audit.c.id, _audit.c.organization_id, _audit.c.chain_seq)
                                          .where(_audit.c.entity_id.in_(part))):
            found[rid] = (org, seq)
    for k in kpa_ids:
        for rid, org, seq in conn.execute(sa.select(_audit.c.id, _audit.c.organization_id, _audit.c.chain_seq)
                                          .where(sa.or_(_text_like(_audit.c.old_value, k), _text_like(_audit.c.new_value, k)))):
            found[rid] = (org, seq)
    for part in _chunks(found):
        conn.execute(_audit.delete().where(_audit.c.id.in_(part)))
    first = {}
    for org, seq in found.values():
        if seq is not None:
            first[org] = min(seq, first.get(org, seq))
    for org, seq in first.items():
        reseal(conn, org, seq)
    out["audit_logs"] = len(found)
    # 2. Role Target audit trail.
    if _has_table(conn, "role_target_audit"):
        n = 0
        for part in _chunks(gone):
            n += conn.execute(_rta.delete().where(sa.or_(_rta.c.entity_id.in_(part), _rta.c.line_id.in_(part)))).rowcount or 0
        for k in kpa_ids:
            n += conn.execute(_rta.delete().where(sa.or_(_text_like(_rta.c.old_value, k), _text_like(_rta.c.new_value, k)))).rowcount or 0
        out["role_target_audit"] = n
    # 3. Organisation-chart responsibilities linked to the KPA keep their text, without the KPA link.
    if _has_table(conn, "hierarchy_responsibilities"):
        n = 0
        for k in kpa_ids:
            for rid, ids in conn.execute(sa.select(_resp.c.id, _resp.c.kpa_ids).where(_text_like(_resp.c.kpa_ids, k))).all():
                kept = [x for x in (_json(ids) or []) if x not in kpa_ids]
                conn.execute(_resp.update().where(_resp.c.id == rid).values(kpa_ids=kept))
                n += 1
        out["hierarchy_responsibilities"] = n
    # 4. Upload histories: the rows that name the KPA (by id or code) are removed from the stored upload.
    for table, cols in ((_batches, ("rows", "decisions")), (_rtu, ("results",))):
        if not _has_table(conn, table.name):
            continue
        n = 0
        hits = set()
        for x in needles:  # one search per KPA id / code (a single OR of hundreds of terms is too large)
            hits |= set(conn.execute(sa.select(table.c.id).where(sa.or_(*[_text_like(table.c[c], x) for c in cols]))).scalars())
        rows = []
        for part in _chunks(hits):
            rows += conn.execute(sa.select(table.c.id, *[table.c[c] for c in cols]).where(table.c.id.in_(part))).all()
        for row in rows:
            values = {}
            for c in cols:
                items = _json(getattr(row, c))
                if isinstance(items, list):
                    kept = [i for i in items if not _mentions(i, needles)]
                    if len(kept) != len(items):
                        values[c] = kept
                        n += len(items) - len(kept)
            if values:
                conn.execute(table.update().where(table.c.id == row.id).values(**values))
        out[table.name] = n
    return out
