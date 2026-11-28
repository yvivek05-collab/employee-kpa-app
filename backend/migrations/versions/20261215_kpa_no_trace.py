"""KPA Library: no trace of deleted KPAs (2026-11-28, user's decision).

KPAs deleted earlier left audit-log entries (the deletion record with the KPA's details, and entries about
the KPA and its rows), Role Target audit rows, chart links and upload-history rows. This removes them with
the same routine the application now runs on every delete (services/kpa_purge.scrub) and re-seals the
audit chain. KPAs that still exist are not touched."""
from alembic import op
import sqlalchemy as sa

revision = '20261215_kpa_no_trace'
down_revision = '20261214_mm_revised_structure'
branch_labels = None
depends_on = None


# The audit-log trigger keeps entries immutable. Only while the KPA purge has set the transaction-local flag
# kpa.kpa_purge = 'on' may it delete entries about a deleted KPA and re-seal the chain (chain columns only).
PURGE_AWARE = """CREATE OR REPLACE FUNCTION reject_audit_mutation() RETURNS trigger AS $$
BEGIN
  IF current_setting('kpa.kpa_purge', true) = 'on' THEN
    IF TG_OP = 'DELETE' THEN
      RETURN OLD;
    END IF;
    IF (OLD.id, OLD.organization_id, OLD.user_id, OLD.action, OLD.entity_type, OLD.entity_id,
        OLD.old_value::text, OLD.new_value::text, OLD.request_id, OLD.ip_address, OLD.user_agent,
        OLD.created_at, OLD.support_session_id, OLD.row_hash)
       IS NOT DISTINCT FROM
       (NEW.id, NEW.organization_id, NEW.user_id, NEW.action, NEW.entity_type, NEW.entity_id,
        NEW.old_value::text, NEW.new_value::text, NEW.request_id, NEW.ip_address, NEW.user_agent,
        NEW.created_at, NEW.support_session_id, NEW.row_hash) THEN
      RETURN NEW;
    END IF;
  END IF;
  IF TG_OP = 'UPDATE'
     AND (OLD.id, OLD.organization_id, OLD.user_id, OLD.action, OLD.entity_type, OLD.entity_id,
          OLD.old_value::text, OLD.new_value::text, OLD.request_id, OLD.ip_address, OLD.user_agent,
          OLD.created_at, OLD.support_session_id)
         IS NOT DISTINCT FROM
         (NEW.id, NEW.organization_id, NEW.user_id, NEW.action, NEW.entity_type, NEW.entity_id,
          NEW.old_value::text, NEW.new_value::text, NEW.request_id, NEW.ip_address, NEW.user_agent,
          NEW.created_at, NEW.support_session_id)
     AND (OLD.row_hash IS NULL OR OLD.row_hash IS NOT DISTINCT FROM NEW.row_hash)
     AND (OLD.chain_seq IS NULL OR (OLD.chain_seq, OLD.chain_hash, OLD.sealed_at)
                                   IS NOT DISTINCT FROM (NEW.chain_seq, NEW.chain_hash, NEW.sealed_at))
  THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'Audit records are immutable';
END;
$$ LANGUAGE plpgsql"""


def upgrade():
    from app.services.kpa_purge import scrub, _json
    conn = op.get_bind()
    if conn.dialect.name == "postgresql":
        op.execute(PURGE_AWARE)
    live = set(conn.execute(sa.text("SELECT id FROM kpa_definitions")).scalars())
    # A code reused by an existing KPA belongs to that KPA now: search such a deleted KPA by id only.
    live_codes = {str(c).strip().casefold() for c in conn.execute(sa.text("SELECT code FROM kpa_definitions")).scalars() if c}
    kpas = {}
    for entity_id, old in conn.execute(sa.text(
            "SELECT entity_id, old_value FROM audit_logs WHERE action IN ('kpa.library.deleted', 'kpa.library.purged') "
            "AND entity_id IS NOT NULL")).all():
        old = _json(old) or {}
        if entity_id and entity_id not in live and isinstance(old, dict):
            code = old.get("code")
            kpas[entity_id] = None if code and str(code).strip().casefold() in live_codes else code
    if kpas:
        scrub(conn, list(kpas.items()))


def downgrade():
    # Removed records cannot be restored; the trigger goes back to "seal only".
    if op.get_bind().dialect.name == "postgresql":
        start, rest = PURGE_AWARE.split("  IF current_setting", 1)
        op.execute(start + "  IF TG_OP = 'UPDATE'" + rest.split("  IF TG_OP = 'UPDATE'", 1)[1])  # = the earlier SEAL_ONLY
