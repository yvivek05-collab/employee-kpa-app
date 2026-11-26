"""Set up the isolated local review instance. No machine-wide database changes."""

import secrets
from pathlib import Path
import sys
import psycopg
from psycopg import sql

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
if (root / "backend/.env").exists():
    raise SystemExit("backend/.env already exists; refusing to overwrite configuration")
password = secrets.token_urlsafe(24) + "!aA1"
db_password = secrets.token_urlsafe(24)
with psycopg.connect(
    "postgresql://kpa_test@127.0.0.1:55432/kpa", autocommit=True
) as connection:
    connection.execute(
        sql.SQL("CREATE ROLE kpa_app LOGIN PASSWORD {}").format(
            sql.Literal(db_password)
        )
    )
    connection.execute("GRANT CONNECT ON DATABASE kpa TO kpa_app")
    connection.execute("GRANT USAGE ON SCHEMA public TO kpa_app")
    connection.execute(
        "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO kpa_app"
    )
    connection.execute("REVOKE UPDATE ON audit_logs, performance_history, employee_project_assignment_history, organization_change_requests FROM kpa_app")
    connection.execute("GRANT DELETE ON appraisal_periods, login_attempts TO kpa_app")
(root / "backend/.env").write_text(
    f'DATABASE_URL=postgresql+psycopg://kpa_app:{db_password}@127.0.0.1:55432/kpa\nJWT_SECRET={secrets.token_urlsafe(48)}\nCOOKIE_SECURE=false\nCORS_ORIGINS=["http://localhost:5173","http://127.0.0.1:5173"]\nFRONTEND_URL=http://localhost:5173\nADMIN_LOGIN_EMAIL=admin@example.org\n',
    encoding="utf-8",
)
import os

os.chdir(root / "backend")
from app.db.session import SessionLocal
from app.seed import seed

with SessionLocal() as db:
    seed(db, "admin@example.org", password)
(root / ".local-access.txt").write_text(
    f"LOCAL REVIEW INSTANCE ONLY\nURL: http://localhost:5173\nUsername: Admin\nEmail: admin@example.org\nPassword: {password}\n\nPostgreSQL listens only on 127.0.0.1:55432. This disposable local cluster uses trust authentication; never expose it or use it in production.\n",
    encoding="utf-8",
)
print(
    "Local review account created. Credentials saved in .local-access.txt (gitignored)."
)
