"""Project MM → Summary Indent Progress register (2026-11-19) and its append-only update history."""
from alembic import op
import sqlalchemy as sa

revision = '20261206_mm_indents'
down_revision = '20261205_project_documents'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'mm_indents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('sl_no', sa.Integer(), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('indenting_department', sa.String(160), nullable=False, server_default=''),
        sa.Column('dealing_officer_id', sa.String(36), sa.ForeignKey('users.id'), index=True),
        sa.Column('do_code', sa.String(20)),
        sa.Column('indent_no', sa.String(80), nullable=False, server_default=''),
        sa.Column('received_date', sa.Date()),
        sa.Column('estimate', sa.Numeric(18, 2)),
        sa.Column('estimate_note', sa.String(60)),
        sa.Column('nit_date', sa.Date()),
        sa.Column('sch_tod', sa.Date()),
        sa.Column('act_tod', sa.Date()),
        sa.Column('price_bid_date', sa.Date()),
        sa.Column('bid_validity_date', sa.Date()),
        sa.Column('at_date', sa.Date()),
        sa.Column('order_value', sa.Numeric(18, 2)),
        sa.Column('agency', sa.String(200)),
        sa.Column('remarks', sa.Text()),
        sa.Column('date_log', sa.JSON()),
        sa.Column('raw', sa.JSON()),
        sa.Column('status', sa.String(10), nullable=False, server_default='Active'),
        sa.Column('archive_reason', sa.Text()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_by', sa.String(36)),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('organization_id', 'sl_no', name='uq_mm_indents_slno'),
        sa.CheckConstraint("status IN ('Active','Archived')", name='ck_mm_indents_status'),
    )
    op.create_table(
        'mm_indent_history',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('record_id', sa.String(36), sa.ForeignKey('mm_indents.id'), nullable=False, index=True),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('by_id', sa.String(36)),
        sa.Column('by_name', sa.String(160), nullable=False),
        sa.Column('action', sa.String(30), nullable=False),
        sa.Column('changes', sa.JSON(), nullable=False),
        sa.Column('remark', sa.Text(), nullable=False, server_default=''),
    )


def downgrade():
    op.drop_table('mm_indent_history')
    op.drop_table('mm_indents')
