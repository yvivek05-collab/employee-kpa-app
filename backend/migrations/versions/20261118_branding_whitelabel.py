"""Company branding fields, white-label footer, branding approval requests.
Existing branding (names, logo) is kept; new fields start empty (defaults apply)."""
from alembic import op
import sqlalchemy as sa

revision = '20261118_branding_whitelabel'
down_revision = '20261117_evidence_rules_files'
branch_labels = None
depends_on = None

TEXT = [('primary_color', 7), ('accent_color', 7), ('welcome_heading', 160), ('welcome_message', 400),
        ('support_email', 254), ('helpdesk', 200), ('privacy_url', 500), ('terms_url', 500), ('powered_by_placement', 10)]


def upgrade():
    add = lambda *a, **k: op.add_column('portal_branding', sa.Column(*a, **k))
    add('favicon', sa.LargeBinary(), nullable=True)
    add('favicon_media_type', sa.String(40), nullable=True)
    add('login_image', sa.LargeBinary(), nullable=True)
    add('login_image_media_type', sa.String(40), nullable=True)
    for name, size in TEXT:
        add(name, sa.String(size), nullable=True)
    add('hide_powered_by', sa.Boolean(), nullable=False, server_default=sa.false())
    op.add_column('organizations', sa.Column('branding_approval', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'branding_requests',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('organization_id', sa.String(36), sa.ForeignKey('organizations.id'), nullable=False, index=True),
        sa.Column('submitted_by', sa.String(36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('submitted_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('logo', sa.LargeBinary(), nullable=True),
        sa.Column('favicon', sa.LargeBinary(), nullable=True),
        sa.Column('login_image', sa.LargeBinary(), nullable=True),
        sa.Column('status', sa.String(20), nullable=False, server_default='Pending'),
        sa.Column('decided_by', sa.String(36), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('remarks', sa.Text(), nullable=True),
    )


def downgrade():
    op.drop_table('branding_requests')
    op.drop_column('organizations', 'branding_approval')
    for column in ['hide_powered_by'] + [n for n, _ in TEXT] + ['login_image_media_type', 'login_image', 'favicon_media_type', 'favicon']:
        op.drop_column('portal_branding', column)
