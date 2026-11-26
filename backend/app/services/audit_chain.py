"""Tamper evidence for the audit log.

* row_hash: SHA-256 of a row's content, computed when the row is written.
* Sealing (python -m app.tools.seal_audit, every 15 minutes on the server) gives each
  company's rows consecutive numbers (chain_seq) and links them:
  chain_hash = SHA-256(previous chain_hash + row_hash).
* Verification recomputes everything. Editing a row, deleting a row or inserting one in
  the middle breaks the chain at that point and is reported.
The application's database account can add audit rows but cannot change or delete them;
it may only fill in the three sealing columns.
"""
import hashlib
import json
from datetime import datetime, timezone
from sqlalchemy import select, func, text
from app.models import AuditLog, Organization

GENESIS = "0" * 64
FIELDS = ["organization_id", "user_id", "action", "entity_type", "entity_id", "old_value", "new_value",
          "request_id", "ip_address", "user_agent", "created_at", "support_session_id"]


def _utc(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat(timespec="microseconds")


def _canonical(values):
    data = dict(values)
    data["created_at"] = _utc(data.get("created_at"))
    for key in ("old_value", "new_value"):
        if isinstance(data.get(key), str):
            data[key] = json.loads(data[key])
    return json.dumps(data, sort_keys=True, separators=(",", ":"), default=str, ensure_ascii=False)


def row_hash(row):
    return hashlib.sha256(_canonical({f: getattr(row, f) for f in FIELDS}).encode()).hexdigest()


def link(previous, row_digest):
    return hashlib.sha256((previous + row_digest).encode()).hexdigest()


def fingerprint_existing(connection):
    """Migration helper: fill row_hash for rows written before fingerprints existed."""
    columns = ", ".join(["id"] + FIELDS)
    rows = connection.execute(text(f"SELECT {columns} FROM audit_logs WHERE row_hash IS NULL")).mappings().all()
    for r in rows:
        digest = hashlib.sha256(_canonical({f: r[f] for f in FIELDS}).encode()).hexdigest()
        connection.execute(text("UPDATE audit_logs SET row_hash = :h WHERE id = :id"), {"h": digest, "id": r["id"]})
    return len(rows)


def seal(db, organization_id=None, batch=5000):
    """Chain every unsealed row (per company, in time order). Returns rows sealed."""
    total = 0
    orgs = [organization_id] if organization_id else list(db.scalars(select(Organization.id)))
    for org in orgs:
        last = db.execute(select(AuditLog.chain_seq, AuditLog.chain_hash).where(
            AuditLog.organization_id == org, AuditLog.chain_seq.is_not(None)).order_by(AuditLog.chain_seq.desc()).limit(1)).first()
        seq, previous = (last[0], last[1]) if last else (0, GENESIS)
        rows = list(db.scalars(select(AuditLog).where(AuditLog.organization_id == org, AuditLog.chain_seq.is_(None))
                               .order_by(AuditLog.created_at, AuditLog.id).limit(batch)))
        now = datetime.now(timezone.utc)
        for row in rows:
            if not row.row_hash:  # written before fingerprints existed and not yet migrated
                continue
            seq += 1
            previous = link(previous, row.row_hash)
            row.chain_seq, row.chain_hash, row.sealed_at = seq, previous, now
            total += 1
        db.flush()
    return total


def verify(db, organization_id):
    """Recompute the company's chain. Returns a report; ok=False names the first problem."""
    previous, expected_seq, checked = GENESIS, 1, 0
    for row in db.scalars(select(AuditLog).where(AuditLog.organization_id == organization_id, AuditLog.chain_seq.is_not(None))
                          .order_by(AuditLog.chain_seq).execution_options(yield_per=1000)):
        problem = None
        if row.chain_seq != expected_seq:
            problem = f"Entry number {expected_seq} is missing (deleted or out of order)."
        elif row_hash(row) != row.row_hash:
            problem = "This entry's content was changed after it was written."
        elif link(previous, row.row_hash) != row.chain_hash:
            problem = "The chain link does not match (entry changed, inserted or re-sealed)."
        if problem:
            return {"ok": False, "checked": checked, "problem": problem, "at_seq": expected_seq, "entry_id": row.id,
                    "entry_time": row.created_at, "action": row.action}
        previous, expected_seq, checked = row.chain_hash, expected_seq + 1, checked + 1
    unsealed = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.organization_id == organization_id, AuditLog.chain_seq.is_(None))) or 0
    changed_unsealed = sum(1 for r in db.scalars(select(AuditLog).where(AuditLog.organization_id == organization_id, AuditLog.chain_seq.is_(None))) if r.row_hash and row_hash(r) != r.row_hash)
    if changed_unsealed:
        return {"ok": False, "checked": checked, "problem": f"{changed_unsealed} recent entr(y/ies) not yet sealed were changed.", "at_seq": None}
    return {"ok": True, "checked": checked, "unsealed": unsealed, "head": previous if checked else None, "last_seq": expected_seq - 1}
