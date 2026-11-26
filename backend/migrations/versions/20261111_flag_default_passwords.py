"""Require a password change for existing accounts whose password is still the employee number."""
from alembic import op
import sqlalchemy as sa
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError

revision = '20261111_flag_default_passwords'
down_revision = '20261110_must_change_password'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    hasher = PasswordHasher()
    rows = bind.execute(sa.text(
        "SELECT u.id, u.password_hash, e.employee_number FROM users u "
        "JOIN employees e ON e.id = u.employee_id WHERE u.must_change_password = false"
    )).all()
    for user_id, password_hash, number in rows:
        try:
            hasher.verify(password_hash, number)
        except (VerificationError, InvalidHashError):
            continue
        bind.execute(sa.text("UPDATE users SET must_change_password = true WHERE id = :id"), {"id": user_id})


def downgrade():
    # The flag cannot be told apart from accounts created after this release; leave it set.
    pass
