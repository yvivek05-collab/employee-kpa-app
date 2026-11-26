"""Evidence backup / export jobs and per-company backup settings."""
from alembic import op
import sqlalchemy as sa

revision = '20261120_evidence_backups'
down_revision = '20261119_audit_chain_support'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('organizations', sa.Column('backup_settings', sa.JSON(), nullable=True))
    op.create_table(
        'backup_jobs',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('requested_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('filters', sa.JSON(), nullable=False),
        sa.Column('options', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('total_files', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('done_files', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('failed_files', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('estimated_bytes', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('size_bytes', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('file_path', sa.String(300), nullable=True),
        sa.Column('encrypted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('delete_after', sa.DateTime(timezone=True), nullable=True),
        sa.Column('downloads', sa.Integer(), nullable=False, server_default='0'),
    )
    op.create_index('ix_backup_org_time', 'backup_jobs', ['organization_id', 'created_at'])


def downgrade():
    op.drop_index('ix_backup_org_time', 'backup_jobs')
    op.drop_table('backup_jobs')
    op.drop_column('organizations', 'backup_settings')
