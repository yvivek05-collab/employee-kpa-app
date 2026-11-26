"""Project MM controls (2026-11-19, second request).

* mm_at_records.date_log: several dates per date column (revisions kept automatically, extra dates with a note).
* mm_at_records.remarks: subjective notes, every entry starts with date and time.
* mm_delegations: a Dealing Officer nominates someone to update their A/T records while on leave; revocable.
* page_visibility: Admin decides which roles see each menu page (tab) of every module.
"""
from alembic import op
import sqlalchemy as sa

revision = '20261204_mm_controls'
down_revision = '20261203_suite_changes'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('mm_at_records', sa.Column('date_log', sa.JSON()))
    op.add_column('mm_at_records', sa.Column('remarks', sa.Text()))
    op.create_table(
        'mm_delegations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('officer_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('delegate_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False, index=True),
        sa.Column('from_date', sa.Date(), nullable=False),
        sa.Column('to_date', sa.Date()),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column('created_by', sa.String(36)),
        sa.Column('revoked_at', sa.DateTime(timezone=True)),
        sa.Column('revoked_by', sa.String(36)),
        sa.Column('revoke_reason', sa.Text()),
    )
    op.create_table(
        'page_visibility',
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), primary_key=True),
        sa.Column('path', sa.String(120), primary_key=True),
        sa.Column('restricted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('role_ids', sa.JSON(), nullable=False),
        sa.Column('updated_by', sa.String(36)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table('page_visibility')
    op.drop_table('mm_delegations')
    op.drop_column('mm_at_records', 'remarks')
    op.drop_column('mm_at_records', 'date_log')
