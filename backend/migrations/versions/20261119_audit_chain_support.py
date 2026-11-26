"""Tamper-evident audit log and consented Super Admin support sessions.

* audit_logs: row_hash, chain_seq, chain_hash, sealed_at, support_session_id. Existing rows
  get their row_hash here and are sealed (chained) by `python -m app.tools.seal_audit`.
* auth_sessions.support_session_id; new table support_sessions.
"""
from alembic import op
import sqlalchemy as sa

revision = '20261119_audit_chain_support'
down_revision = '20261118_branding_whitelabel'
branch_labels = None
depends_on = None


def upgrade():
    add = lambda *a, **k: op.add_column('audit_logs', sa.Column(*a, **k))
    add('row_hash', sa.String(64), nullable=True)
    add('chain_seq', sa.Integer(), nullable=True)
    add('chain_hash', sa.String(64), nullable=True)
    add('sealed_at', sa.DateTime(timezone=True), nullable=True)
    add('support_session_id', sa.String(36), nullable=True)
    op.create_index('ix_audit_chain', 'audit_logs', ['organization_id', 'chain_seq'], unique=True)
    op.add_column('auth_sessions', sa.Column('support_session_id', sa.String(36), nullable=True))
    op.create_table(
        'support_sessions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('super_admin_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('target_user_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('consent_method', sa.String(20), nullable=False),
        sa.Column('consent_reference', sa.String(300), nullable=True),
        sa.Column('consent_by', sa.String(36), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('decision_remarks', sa.Text(), nullable=True),
        sa.Column('requested_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('valid_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ended_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('auth_session_id', sa.String(36), nullable=True),
    )
    op.create_index('ix_support_org_time', 'support_sessions', ['organization_id', 'requested_at'])
    if op.get_bind().dialect.name == "postgresql":
        # Entries stay immutable and undeletable. The only change allowed is filling in the
        # fingerprint once and the chain seal once; the content itself can never change.
        op.execute(SEAL_ONLY)
    # Fingerprint the rows that already exist.
    from app.services.audit_chain import fingerprint_existing
    fingerprint_existing(op.get_bind())


SEAL_ONLY = """CREATE OR REPLACE FUNCTION reject_audit_mutation() RETURNS trigger AS $$
BEGIN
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

ALL_BLOCKED = """CREATE OR REPLACE FUNCTION reject_audit_mutation() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'Audit records are immutable'; END;
$$ LANGUAGE plpgsql"""


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute(ALL_BLOCKED)
    op.drop_index('ix_support_org_time', 'support_sessions')
    op.drop_table('support_sessions')
    op.drop_column('auth_sessions', 'support_session_id')
    op.drop_index('ix_audit_chain', 'audit_logs')
    for column in ['support_session_id', 'sealed_at', 'chain_hash', 'chain_seq', 'row_hash']:
        op.drop_column('audit_logs', column)
