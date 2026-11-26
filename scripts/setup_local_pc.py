"""Create a fresh local database for this PC and the first administrator.

Uses the same layout as the Ubuntu server installer (deploy/ubuntu/install.sh):
an owner role for migrations and a restricted runtime role for the application.

Run with the project's virtual environment while the local PostgreSQL is up:
    .venv\\Scripts\\python.exe scripts\\setup_local_pc.py [--port 55432]

Refuses to run if the `kpa` database already exists, so it never overwrites data.
"""

import argparse
import os
import secrets
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg import sql

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, default=55432)
parser.add_argument("--superuser", default="postgres")
parser.add_argument("--frontend-port", type=int, default=5173)
args = parser.parse_args()

root = Path(__file__).resolve().parents[1]
backend = root / "backend"
admin_dsn = f"postgresql://{args.superuser}@127.0.0.1:{args.port}/postgres"


def token(n=24):
    return secrets.token_urlsafe(n).replace("-", "x").replace("_", "y")


owner_password, app_password = token(), token()
admin_password = secrets.token_urlsafe(12) + "!aA1"
employee_password = secrets.token_urlsafe(12) + "!aA1"

with psycopg.connect(admin_dsn, autocommit=True) as connection:
    if connection.execute("SELECT 1 FROM pg_database WHERE datname = 'kpa'").fetchone():
        raise SystemExit("Database 'kpa' already exists; refusing to overwrite it.")
    for role, password in (("kpa_owner", owner_password), ("kpa_app", app_password)):
        exists = connection.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        connection.execute(
            sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
                sql.SQL("ALTER" if exists else "CREATE"), sql.Identifier(role), sql.Literal(password)
            )
        )
    connection.execute("CREATE DATABASE kpa OWNER kpa_owner ENCODING 'UTF8' TEMPLATE template0")

origins = [f"http://{host}:{args.frontend_port}" for host in ("localhost", "127.0.0.1")]
env = backend / ".env"
if env.exists():
    env.replace(backend / ".env.previous")
env.write_text(
    f"DATABASE_URL=postgresql+psycopg://kpa_app:{app_password}@127.0.0.1:{args.port}/kpa\n"
    f"JWT_SECRET={secrets.token_urlsafe(48)}\n"
    "COOKIE_SECURE=false\n"
    f"CORS_ORIGINS={str(origins).replace(chr(39), chr(34))}\n"
    f"FRONTEND_URL={origins[0]}\n"
    "ADMIN_LOGIN_EMAIL=admin@example.org\n"
    "# Used only for migrations (not read by the application).\n"
    f"# OWNER_DATABASE_PASSWORD={owner_password}\n",
    encoding="utf-8",
)

owner_env = dict(os.environ, DATABASE_URL=f"postgresql+psycopg://kpa_owner:{owner_password}@127.0.0.1:{args.port}/kpa")
subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=backend, env=owner_env, check=True)

grants = (root / "deploy/ubuntu/grants.sql").read_text(encoding="utf-8")
with psycopg.connect(f"postgresql://{args.superuser}@127.0.0.1:{args.port}/kpa", autocommit=True) as connection:
    for statement in grants.split(";"):
        lines = [line for line in statement.splitlines() if line.strip() and not line.strip().startswith("--")]
        if lines:
            connection.execute("\n".join(lines))

seed_env = dict(owner_env, SEED_ADMIN_EMAIL="admin@example.org", SEED_ADMIN_PASSWORD=admin_password)
subprocess.run([sys.executable, "-m", "app.seed"], cwd=backend, env=seed_env, check=True)

(root / ".local-access.txt").write_text(
    "LOCAL TEST INSTANCE ON THIS PC ONLY\n"
    f"URL: {origins[1]}\n"
    "Administrator username: Admin   (or admin@example.org)\n"
    f"Administrator password: {admin_password}\n"
    f"Suggested password for test employee accounts: {employee_password}\n\n"
    f"PostgreSQL listens only on 127.0.0.1:{args.port} with local trust authentication. Never expose it.\n",
    encoding="utf-8",
)
print("Local database ready. Sign-in details saved in .local-access.txt (not committed).")
