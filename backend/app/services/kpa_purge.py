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
