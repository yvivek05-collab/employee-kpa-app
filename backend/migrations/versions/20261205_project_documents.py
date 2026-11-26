"""LOA and contract effective-date documents (Project MM → Approval & Contract Data)."""
from alembic import op
import sqlalchemy as sa

revision = '20261205_project_documents'
down_revision = '20261204_mm_controls'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'pm_project_documents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id'), nullable=False, index=True),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('file_name', sa.String(240), nullable=False),
        sa.Column('media_type', sa.String(100), nullable=False),
        sa.Column('size', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(64), nullable=False),
        sa.Column('storage_path', sa.String(300)),
        sa.Column('stored_bytes', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('scan_status', sa.String(20), nullable=False, server_default='not_scanned'),
        sa.Column('uploaded_by', sa.String(36)),
        sa.Column('uploaded_by_name', sa.String(160), nullable=False, server_default=''),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('deleted_at', sa.DateTime(timezone=True)),
        sa.Column('deleted_by', sa.String(36)),
        sa.CheckConstraint("kind IN ('loa','effective')", name='ck_pm_project_documents_kind'),
    )


def downgrade():
    op.drop_table('pm_project_documents')
