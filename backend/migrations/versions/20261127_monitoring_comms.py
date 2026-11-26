"""Project Monitoring, stage 5: NoteSheet & Approval, Contacts.

Adds setting notesheet_retention_days and permission windows notesheet, contacts."""
from alembic import op
import sqlalchemy as sa
import uuid

revision = '20261127_monitoring_comms'
down_revision = '20261126_monitoring_capex'
branch_labels = None
depends_on = None

CODES = [f"pm.{w}.{a}" for w in ("notesheet", "contacts") for a in ("view", "create", "edit", "delete", "approve")]


def upgrade():
    op.add_column('pm_settings', sa.Column('notesheet_retention_days', sa.Integer(), nullable=False, server_default='30'))
    op.create_table(
        'pm_notesheet_formats',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('template', sa.Text(), nullable=False, server_default=''),
        sa.Column('active', sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        'pm_notesheets',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('ref_no', sa.String(40), nullable=False),
        sa.Column('format_id', sa.String(36)),
        sa.Column('subject', sa.String(200), nullable=False),
        sa.Column('body', sa.Text(), nullable=False, server_default=''),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='SET NULL')),
        sa.Column('created_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('status', sa.String(12), nullable=False, server_default='Draft'),
        sa.Column('holder_id', sa.String(36), sa.ForeignKey('users.id')),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint('organization_id', 'ref_no', name='uq_pm_notesheet_ref'),
        sa.CheckConstraint("status IN ('Draft','Pending','Returned','Approved','Rejected','Closed')", name='ck_pm_notesheet_status'),
    )
    op.create_index('ix_pm_ns_holder', 'pm_notesheets', ['holder_id', 'status'])
    op.create_table(
        'pm_notesheet_actions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('notesheet_id', sa.String(36), sa.ForeignKey('pm_notesheets.id', ondelete='CASCADE'), nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('from_id', sa.String(36)),
        sa.Column('to_id', sa.String(36)),
        sa.Column('action', sa.String(30), nullable=False),
        sa.Column('comment', sa.Text(), nullable=False, server_default=''),
    )
    op.create_index('ix_pm_nsa_ns', 'pm_notesheet_actions', ['notesheet_id'])
    op.create_table(
        'pm_notesheet_trash',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id'), primary_key=True),
        sa.Column('notesheet_id', sa.String(36), sa.ForeignKey('pm_notesheets.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('trashed_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('purged', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        'pm_contacts',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('designation', sa.String(120), nullable=False, server_default=''),
        sa.Column('dept', sa.String(120), nullable=False, server_default=''),
        sa.Column('organisation', sa.String(160), nullable=False, server_default=''),
        sa.Column('phone', sa.String(40), nullable=False, server_default=''),
        sa.Column('mobile', sa.String(40), nullable=False, server_default=''),
        sa.Column('email', sa.String(160), nullable=False, server_default=''),
        sa.Column('category', sa.String(30), nullable=False, server_default='Internal'),
        sa.Column('remarks', sa.Text(), nullable=False, server_default=''),
    )
    conn = op.get_bind()
    existing = {r[0] for r in conn.execute(sa.text("SELECT code FROM permissions WHERE code LIKE 'pm.%'"))}
    for code in CODES:
        if code not in existing:
            conn.execute(sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"), {"id": str(uuid.uuid4()), "code": code})


def downgrade():
    conn = op.get_bind()
    codes = ", ".join(f"'{c}'" for c in CODES)
    conn.execute(sa.text(f"DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code IN ({codes}))"))
    conn.execute(sa.text(f"DELETE FROM permissions WHERE code IN ({codes})"))
    for table in ('pm_contacts', 'pm_notesheet_trash', 'pm_notesheet_actions', 'pm_notesheets', 'pm_notesheet_formats'):
        op.drop_table(table)
    op.drop_column('pm_settings', 'notesheet_retention_days')
