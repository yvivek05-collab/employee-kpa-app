"""Built-in software owner (Super Admin "Ayansh"), independent of the organisation's admins.
Created only if missing; an existing owner's password is never changed by an install."""
from alembic import op

revision = '20261113c_software_owner'
down_revision = '20261113b_super_admin_branding'
branch_labels = None
depends_on = None


def upgrade():
    from app.services.owner import ensure_owner

    ensure_owner(op.get_bind(), legacy=True)  # users.is_owner arrives in 20261121_owner_flag


def downgrade():
    pass  # The owner account is kept.
