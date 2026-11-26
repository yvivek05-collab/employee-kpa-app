"""Custom Table Builder: custom_tables, versions, rows, row files and the append-only audit trail."""
from alembic import op
import sqlalchemy as sa

revision = '20261201_custom_tables'
down_revision = '20261130_org_governance'
branch_labels = None
depends_on = None


def _stamp(prefix=""):
    return [
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
    ]


def upgrade():
    op.create_table(
        'custom_tables',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('code', sa.String(40), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('description', sa.Text(), nullable=False, server_default=''),
        sa.Column('menu', sa.String(40), nullable=False),
        sa.Column('scope', sa.String(10), nullable=False, server_default='common'),
        sa.Column('links', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(10), nullable=False, server_default='Draft'),
        sa.Column('permissions', sa.JSON(), nullable=False),
        sa.Column('current_version', sa.Integer()),
        sa.Column('status_reason', sa.Text(), nullable=False, server_default=''),
        *_stamp(),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_by', sa.String(36)),
        sa.UniqueConstraint('organization_id', 'code', name='uq_custom_tables_code'),
        sa.CheckConstraint("status IN ('Draft','Published','Inactive','Archived','Deleted')", name='ck_custom_tables_status'),
        sa.CheckConstraint("scope IN ('common','project')", name='ck_custom_tables_scope'),
    )
    op.create_table(
        'custom_table_versions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('table_id', sa.String(36), sa.ForeignKey('custom_tables.id'), nullable=False, index=True),
        sa.Column('version_no', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(12), nullable=False, server_default='Draft'),
        sa.Column('definition', sa.JSON(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        *_stamp(),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('published_at', sa.DateTime(timezone=True)),
        sa.Column('published_by', sa.String(36)),
        sa.UniqueConstraint('table_id', 'version_no', name='uq_custom_table_version'),
        sa.CheckConstraint("status IN ('Draft','Published','Superseded','Discarded')", name='ck_custom_table_versions_status'),
    )
    op.create_table(
        'custom_table_rows',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('table_id', sa.String(36), sa.ForeignKey('custom_tables.id'), nullable=False),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('serial_no', sa.Integer(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('links', sa.JSON(), nullable=False),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), index=True),
        sa.Column('department_id', sa.String(36)),
        sa.Column('status', sa.String(10), nullable=False, server_default='Draft'),
        sa.Column('version_no', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
        sa.Column('submitted_at', sa.DateTime(timezone=True)),
        sa.Column('submitted_by', sa.String(36)),
        sa.Column('approved_at', sa.DateTime(timezone=True)),
        sa.Column('approved_by', sa.String(36)),
        *_stamp(),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_by', sa.String(36)),
        sa.Column('deleted_at', sa.DateTime(timezone=True)),
        sa.Column('deleted_by', sa.String(36)),
        sa.Column('delete_reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('lock', sa.Integer(), nullable=False, server_default='1'),
        sa.CheckConstraint("status IN ('Draft','Submitted','Approved','Rejected')", name='ck_custom_rows_status'),
    )
    op.create_index('ix_custom_rows_table', 'custom_table_rows', ['table_id', 'deleted_at'])
    op.create_table(
        'custom_table_files',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('table_id', sa.String(36), sa.ForeignKey('custom_tables.id'), nullable=False),
        sa.Column('row_id', sa.String(36), sa.ForeignKey('custom_table_rows.id'), nullable=False),
        sa.Column('column_key', sa.String(40)),
        sa.Column('file_name', sa.String(255), nullable=False),
        sa.Column('media_type', sa.String(120), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('stored_bytes', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('scan_status', sa.String(20), nullable=False, server_default='not_scanned'),
        sa.Column('storage_path', sa.String(400)),
        *_stamp(),
        sa.Column('removed_at', sa.DateTime(timezone=True)),
        sa.Column('removed_by', sa.String(36)),
    )
    op.create_index('ix_custom_files_row', 'custom_table_files', ['row_id'])
    op.create_table(
        'custom_table_audit',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False),
        sa.Column('table_id', sa.String(36), sa.ForeignKey('custom_tables.id'), nullable=False),
        sa.Column('row_id', sa.String(36)),
        sa.Column('version_no', sa.Integer()),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('user_id', sa.String(36)),
        sa.Column('user_name', sa.String(160), nullable=False, server_default=''),
        sa.Column('user_role', sa.String(300), nullable=False, server_default=''),
        sa.Column('action', sa.String(40), nullable=False),
        sa.Column('field', sa.String(200), nullable=False, server_default=''),
        sa.Column('old_value', sa.JSON()),
        sa.Column('new_value', sa.JSON()),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
    )
    op.create_index('ix_custom_audit_table', 'custom_table_audit', ['table_id', 'at'])
    op.create_index('ix_custom_audit_row', 'custom_table_audit', ['row_id'])


def downgrade():
    for table in ('custom_table_audit', 'custom_table_files', 'custom_table_rows', 'custom_table_versions', 'custom_tables'):
        op.drop_table(table)
