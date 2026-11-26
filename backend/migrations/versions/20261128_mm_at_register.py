"""Project MM: Online A/T Register (records, change history, settings) and permissions mm.atr.*."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = '20261128_mm_at_register'
down_revision = '20261127_monitoring_comms'
branch_labels = None
depends_on = None

CODES = ["mm.atr.view", "mm.atr.create", "mm.atr.edit", "mm.atr.all", "mm.atr.archive"]


def upgrade():
    op.create_table(
        'mm_settings',
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), primary_key=True),
        sa.Column('departments', sa.JSON()),
    )
    op.create_table(
        'mm_at_records',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('sl_no', sa.Integer(), nullable=False),
        sa.Column('indent_no', sa.String(80), nullable=False),
        sa.Column('indenting_department', sa.String(160), nullable=False),
        sa.Column('tender_no', sa.String(80), nullable=False),
        sa.Column('tender_date', sa.Date(), nullable=False),
        sa.Column('bidding_type', sa.String(10), nullable=False),
        sa.Column('last_receipt_date', sa.Date(), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('estimate_net', sa.Numeric(18, 2), nullable=False),
        sa.Column('estimate_gross', sa.Numeric(18, 2), nullable=False),
        sa.Column('sanction_type', sa.String(20), nullable=False),
        sa.Column('tender_mode', sa.String(30), nullable=False),
        sa.Column('bids_received', sa.Integer()),
        sa.Column('tech_disqualified', sa.Integer()),
        sa.Column('price_bids_opened', sa.Integer()),
        sa.Column('l1_awarded', sa.String(3)),
        sa.Column('at_no', sa.String(80)),
        sa.Column('at_date', sa.Date()),
        sa.Column('contractor', sa.String(200)),
        sa.Column('order_net', sa.Numeric(18, 2)),
        sa.Column('order_gross', sa.Numeric(18, 2)),
        sa.Column('delivery_date', sa.Date()),
        sa.Column('negotiation', sa.String(3)),
        sa.Column('negotiation_savings', sa.Numeric(18, 2)),
        sa.Column('msme', sa.String(3)),
        sa.Column('integrity_pact', sa.String(3)),
        sa.Column('ip_bidders', sa.Integer()),
        sa.Column('dealing_officer_id', sa.String(36), sa.ForeignKey('users.id')),
        sa.Column('status', sa.String(10), nullable=False, server_default='Active'),
        sa.Column('archive_reason', sa.Text()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_by', sa.String(36)),
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        sa.UniqueConstraint('organization_id', 'sl_no', name='uq_mm_at_slno'),
        sa.CheckConstraint("status IN ('Active','Archived')", name='ck_mm_at_status'),
        sa.CheckConstraint('tender_date <= last_receipt_date', name='ck_mm_at_tender_dates'),
        sa.CheckConstraint('at_date IS NULL OR at_date >= tender_date', name='ck_mm_at_at_date'),
        sa.CheckConstraint('price_bids_opened IS NULL OR price_bids_opened <= bids_received', name='ck_mm_at_price_bids'),
        sa.CheckConstraint('tech_disqualified IS NULL OR tech_disqualified <= bids_received', name='ck_mm_at_disqualified'),
    )
    op.create_index('ix_mm_at_officer', 'mm_at_records', ['dealing_officer_id'])
    op.create_table(
        'mm_at_history',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('record_id', sa.String(36), sa.ForeignKey('mm_at_records.id'), nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('by_id', sa.String(36)),
        sa.Column('by_name', sa.String(160), nullable=False),
        sa.Column('action', sa.String(30), nullable=False),
        sa.Column('changes', sa.JSON(), nullable=False),
        sa.Column('remark', sa.Text(), nullable=False, server_default=''),
    )
    op.create_index('ix_mm_at_history_record', 'mm_at_history', ['record_id'])
    conn = op.get_bind()
    existing = {r[0] for r in conn.execute(sa.text("SELECT code FROM permissions WHERE code LIKE 'mm.%'"))}
    for code in CODES:
        if code not in existing:
            conn.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"), {"id": str(uuid.uuid4()), "code": code})


def downgrade():
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code LIKE 'mm.%')"))
    conn.execute(sa.text("DELETE FROM permissions WHERE code LIKE 'mm.%'"))
    for table in ('mm_at_history', 'mm_at_records', 'mm_settings'):
        op.drop_table(table)
