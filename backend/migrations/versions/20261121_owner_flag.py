"""Software owner flag and audit archive.

* users.is_owner marks the software owner instead of its login, so a Super Admin can
  change the owner's login ID without an install recreating a second "Ayansh" account.
* organizations.audit_archived_before: audit entries before it were archived (downloaded)
  by the Super Admin and are hidden from the audit screens; nothing is deleted."""
from alembic import op
import sqlalchemy as sa

revision = '20261121_owner_flag'
down_revision = '20261120_evidence_backups'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('is_owner', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE users SET is_owner = TRUE WHERE lower(email) = 'ayansh'")
    op.add_column('organizations', sa.Column('audit_archived_before', sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column('organizations', 'audit_archived_before')
    op.drop_column('users', 'is_owner')
