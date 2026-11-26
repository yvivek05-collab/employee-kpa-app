"""Evidence rules and file storage.

* performance_evidence: storage_path (file in the evidence folder), stored_bytes, module,
  scan_status, duration_seconds, deleted_at/by. Existing files stay in the database
  (stored_bytes = their size) until `python -m app.tools.move_evidence` moves them.
* organizations.evidence_formats: formats the Super Admin permits (NULL = all).
* kpa_evidence_policies.rules: the Company Admin's rules (NULL = previous behaviour).
* kpa_definitions.evidence_extensions: accepted formats for one KPA (NULL = module rule).
"""
from alembic import op
import sqlalchemy as sa

revision = '20261117_evidence_rules_files'
down_revision = '20261116_company_storage'
branch_labels = None
depends_on = None


def upgrade():
    add = lambda *a, **k: op.add_column('performance_evidence', sa.Column(*a, **k))
    add('storage_path', sa.String(300), nullable=True)
    add('stored_bytes', sa.BigInteger(), nullable=False, server_default='0')
    add('module', sa.String(30), nullable=False, server_default='kpa')
    add('scan_status', sa.String(20), nullable=False, server_default='not_scanned')
    add('duration_seconds', sa.Integer(), nullable=True)
    add('deleted_at', sa.DateTime(timezone=True), nullable=True)
    add('deleted_by', sa.String(36), nullable=True)
    op.execute("UPDATE performance_evidence SET stored_bytes = coalesce(length(content), 0), scan_status = 'legacy'")
    op.add_column('organizations', sa.Column('evidence_formats', sa.JSON(), nullable=True))
    op.add_column('kpa_evidence_policies', sa.Column('rules', sa.JSON(), nullable=True))
    op.add_column('kpa_definitions', sa.Column('evidence_extensions', sa.JSON(), nullable=True))


def downgrade():
    op.drop_column('kpa_definitions', 'evidence_extensions')
    op.drop_column('kpa_evidence_policies', 'rules')
    op.drop_column('organizations', 'evidence_formats')
    for column in ['deleted_by', 'deleted_at', 'duration_seconds', 'scan_status', 'module', 'stored_bytes', 'storage_path']:
        op.drop_column('performance_evidence', column)
