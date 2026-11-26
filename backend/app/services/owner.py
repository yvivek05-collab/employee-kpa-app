"""The software owner: a built-in Super Admin that exists on every installation,
independent of the organisation's administrators.

Default login: Ayansh (not case-sensitive). A Super Admin can change the owner's login
ID later; the account is marked with users.is_owner, so installs find it by that flag and
never recreate a second owner. Only a one-way hash of the default password is kept here;
the password itself is not stored anywhere in the software. The owner can change it with
Change password; installs never reset it once the account exists.
"""
import uuid
from datetime import datetime, timezone
from sqlalchemy import text

OWNER_LOGIN = "ayansh"
OWNER_NAME = "Ayansh"
OWNER_DEFAULT_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$teA5g3D5qvSu2hZBZC+P7g$"
    "5kgTtKwq1auLInUse4jvNMJPcdBLyjYQaHsHQHEc+vo"
)


def ensure_owner(connection, legacy=False):
    """Create the owner account if missing; keep it a Super Admin if it exists.
    Works with a SQLAlchemy Connection or Session (uses plain SQL so it is safe
    inside migrations). `legacy` is for migrations that run before users.is_owner
    exists. Returns 'created', 'kept' or 'no-organisation'."""
    org = connection.execute(
        text("SELECT id FROM organizations WHERE is_active = :yes ORDER BY created_at LIMIT 1"),
        {"yes": True},
    ).first()
    if not org:
        return "no-organisation"
    existing = None
    if not legacy:
        existing = connection.execute(
            text("SELECT id FROM users WHERE is_owner = :yes ORDER BY created_at LIMIT 1"), {"yes": True}
        ).first()
    if not existing:
        existing = connection.execute(
            text("SELECT id FROM users WHERE lower(email) = :login"), {"login": OWNER_LOGIN}
        ).first()
    if existing:
        connection.execute(
            text("UPDATE users SET is_super_admin = :yes, is_active = :yes" + ("" if legacy else ", is_owner = :yes") + " WHERE id = :id"),
            {"yes": True, "id": existing[0]},
        )
        return "kept"
    now = datetime.now(timezone.utc)
    connection.execute(
        text(
            "INSERT INTO users (id, created_at, updated_at, email, full_name, password_hash,"
            " organization_id, is_active, show_dashboard, show_reports, must_change_password,"
            " is_super_admin" + ("" if legacy else ", is_owner") + ") VALUES (:id, :now, :now, :login, :name, :hash, :org, :yes, :yes,"
            " :yes, :no, :yes" + ("" if legacy else ", :yes") + ")"
        ),
        {"id": str(uuid.uuid4()), "now": now, "login": OWNER_LOGIN, "name": OWNER_NAME,
         "hash": OWNER_DEFAULT_HASH, "org": org[0], "yes": True, "no": False},
    )
    return "created"
