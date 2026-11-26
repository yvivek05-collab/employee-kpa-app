"""Remove demo / test data (2026-11-20).

    python -m app.cleanup_demo            # report only: what would be deleted
    python -m app.cleanup_demo --apply    # delete it

A record is "demo" when one of its text columns (name, code, title, email, file name, ...) contains
the word DEMO in any case (DEMO001, Demo Document, demo@...), but not words like "demolition".
Each such record is deleted with everything linked to it (services/kpa_purge.delete_linked),
including uploaded files. The company itself (organisation code "DEMO") and the audit log are never
touched. The report lists every record found and how many linked rows go with them, so check it
before running --apply.
"""
import re
import sys
from sqlalchemy import inspect, text, String, Text
from app.db.session import SessionLocal
from app.services.kpa_purge import delete_linked, linked_rows

# "demolish", "demolition" are real work; "<prefix>/Proj/..." is a project number (the prefix is a
# Project Monitoring setting), so it never marks a record as demo by itself.
WORD = re.compile(r'demo(?!li)(?!/proj/)', re.IGNORECASE)
SKIP_TABLES = {'organizations', 'audit_logs', 'alembic_version', 'portal_branding'}
NEVER = {'audit_logs', 'organizations'}


def find(conn):
    insp = inspect(conn)
    found = {}
    for table in insp.get_table_names():
        if table in SKIP_TABLES:
            continue
        cols = insp.get_columns(table)
        names = [c['name'] for c in cols]
        if 'id' not in names:
            continue
        textual = [c['name'] for c in cols if isinstance(c['type'], (String, Text)) and c['name'] not in (
            'id', 'organization_id', 'created_by', 'updated_by', 'password_hash', 'sha256', 'storage_path')]
        if not textual:
            continue
        sel = ', '.join(f'"{c}"' for c in ['id'] + textual)
        for row in conn.execute(text(f'SELECT {sel} FROM "{table}"')):
            hits = [f'{c}={v!s:.60}' for c, v in zip(textual, row[1:]) if isinstance(v, str) and WORD.search(v)]
            if hits:
                found.setdefault(table, {})[row[0]] = hits
    return found


def main(apply):
    from app.core.config import settings
    with SessionLocal() as db:
        conn = db.connection()
        found = find(conn)
        if not found:
            print('No demo records found.')
            return
        print('Demo records found:')
        for table, rows in sorted(found.items()):
            print(f'\n  {table} ({len(rows)})')
            for key, hits in rows.items():
                print(f'    {key}: ' + '; '.join(hits))
        roots = {t: set(rows) for t, rows in found.items()}
        linked, _, _, clears = linked_rows(conn, roots, NEVER, nullify=True)
        print('\nRows deleted in total, per table (demo records plus everything linked to them):')
        for table, ids in sorted(linked.items()):
            print(f'  {table}: {len(ids)}')
        links = sorted({f'{t}.{c}' for t, c, _ in clears})
        if links:
            print('\nOptional links cleared (the rows stay): ' + ', '.join(links))
        if not apply:
            print('\nNothing deleted. Run again with --apply to delete the rows above.')
            return
        counts, _ = delete_linked(conn, roots, settings().evidence_dir, NEVER, nullify=True)
        db.commit()
        print(f'\nDeleted {sum(counts.values())} rows.')


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    main('--apply' in sys.argv)
