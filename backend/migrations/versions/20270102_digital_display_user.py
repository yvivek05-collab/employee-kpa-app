"""Create the requested display-only Digital account without changing existing users."""
import uuid
from datetime import datetime, timezone

from alembic import op
from argon2 import PasswordHasher
from sqlalchemy import text

revision = "20270102_digital_display_user"
down_revision = "20270101_boo_contract_type"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    if connection.execute(text("SELECT id FROM users WHERE lower(email) = :login"), {"login": "digital"}).first():
        return  # Never overwrite an existing account or its password.
    tv = connection.execute(text("SELECT organization_id FROM users WHERE lower(email) = :login"), {"login": "tv"}).first()
    if tv:
        org_id = tv[0]
    else:
        organizations = connection.execute(text("SELECT id FROM organizations WHERE is_active = :active"), {"active": True}).fetchall()
        if len(organizations) != 1:
            return  # Do not guess which organisation should own this account.
        org_id = organizations[0][0]
    connection.execute(text("""INSERT INTO users
        (id, created_at, updated_at, email, full_name, password_hash, organization_id,
         is_active, display_unit, show_dashboard, show_reports, must_change_password, is_super_admin, is_owner)
        VALUES (:id, :now, :now, :login, :name, :password, :org,
                :yes, :yes, :no, :no, :no, :no, :no)"""),
        {"id": str(uuid.uuid4()), "now": datetime.now(timezone.utc), "login": "digital",
         "name": "Digital Display", "password": PasswordHasher().hash("1234"),
         "org": org_id, "yes": True, "no": False})


def downgrade():
    pass  # Preserve account data and any subsequent changes.
