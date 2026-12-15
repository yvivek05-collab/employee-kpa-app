#!/usr/bin/env bash
# Employee KPA Management - installer / updater for Ubuntu Server (22.04 or newer).
#
# Not yet run on a real Ubuntu machine: written and reviewed on Windows, with the
# same database layout and grants exercised against PostgreSQL 18 there.
#
# Run from the unpacked package folder on the server:
#     sudo bash install.sh
#
# Safe to run again: a second run updates the code, applies new database
# migrations and restarts the services. It never resets existing passwords,
# secrets or data.
#
# Optional environment variables:
#   KPA_ADMIN_EMAIL   first administrator's email      (default admin@example.org)
#   KPA_EXTRA_ORIGINS extra browser addresses, comma separated,
#                     e.g. "http://kpa.rsp.local,http://10.0.0.25"
#   KPA_HTTP_PORT     port this app is served on       (default 80, or the first
#                     free port from 8080 when another app already uses 80)
#
# Other applications on the same server are left alone: the installer adds its own
# nginx site, systemd service, database and roles, and nothing else.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this installer with sudo: sudo bash install.sh" >&2
  exit 1
fi

PKG_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR=/opt/kpa
ENV_FILE="$APP_DIR/backend/.env"
SECRETS_FILE=/root/kpa-credentials.txt
ADMIN_EMAIL="${KPA_ADMIN_EMAIL:-admin@example.org}"
PORTS_FILE=/etc/kpa-ports.env
DB_NAME=kpa
DB_OWNER=kpa_owner
DB_APP=kpa_app

for required in backend/app backend/migrations backend/alembic.ini backend/requirements.lock.txt frontend/index.html; do
  if [[ ! -e "$PKG_DIR/$required" ]]; then
    echo "Package is incomplete: $required is missing next to install.sh" >&2
    exit 1
  fi
done

random_secret() { python3 -c "import secrets; print(secrets.token_urlsafe($1))"; }
# URL-safe alphabet only, so the value can sit inside a database URL unescaped.
random_password() { python3 -c "import secrets; print(secrets.token_urlsafe(24).replace('-', 'x').replace('_', 'y'))"; }

# This server may host other applications. Choose ports that are free and never
# touch another application's web site, service or database.
port_in_use() { ss -Hltn "sport = :$1" 2>/dev/null | grep -q .; }
first_free_port() {
  local port="$1"
  while port_in_use "$port"; do port=$((port + 1)); done
  echo "$port"
}
if [[ -f "$PORTS_FILE" ]]; then
  # A previous run already chose the ports; keep them so the address never changes.
  # shellcheck disable=SC1090
  source "$PORTS_FILE"
else
  if [[ -n "${KPA_HTTP_PORT:-}" ]]; then
    HTTP_PORT="$KPA_HTTP_PORT"
    if port_in_use "$HTTP_PORT"; then
      echo "Port $HTTP_PORT is already used by another application. Choose a free KPA_HTTP_PORT." >&2
      exit 1
    fi
  elif port_in_use 80; then
    HTTP_PORT="$(first_free_port 8080)"
    echo "==> Port 80 is used by another application; this app will be served on port $HTTP_PORT"
  else
    HTTP_PORT=80
  fi
  BACKEND_PORT="$(first_free_port 8017)"
  printf 'HTTP_PORT=%s\nBACKEND_PORT=%s\n' "$HTTP_PORT" "$BACKEND_PORT" >"$PORTS_FILE"
fi

echo "==> Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y postgresql python3 python3-venv python3-pip rsync curl
# ffprobe (part of ffmpeg) reads video length for the maximum-duration evidence rule.
apt-get install -y ffmpeg

NGINX_NEW=0
if ! command -v nginx >/dev/null 2>&1; then
  # A fresh nginx tries to start its placeholder site on port 80, which fails when
  # another application owns that port. Install it without starting it.
  NGINX_NEW=1
  POLICY_ADDED=0
  if [[ ! -e /usr/sbin/policy-rc.d ]]; then
    printf '#!/bin/sh\nexit 101\n' >/usr/sbin/policy-rc.d
    chmod +x /usr/sbin/policy-rc.d
    POLICY_ADDED=1
  fi
  apt-get install -y nginx
  if [[ $POLICY_ADDED -eq 1 ]]; then rm -f /usr/sbin/policy-rc.d; fi
fi

# The application is developed and tested on Python 3.12. Ubuntu 24.04 ships it;
# older releases get it from the deadsnakes archive.
PYTHON=python3
if ! python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "==> Installing Python 3.12 (this Ubuntu release ships an older Python)"
  apt-get install -y software-properties-common
  add-apt-repository -y ppa:deadsnakes/ppa
  apt-get update -y
  apt-get install -y python3.12 python3.12-venv
  PYTHON=python3.12
fi

echo "==> Creating service account and folders"
id -u kpa >/dev/null 2>&1 || useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin kpa
mkdir -p "$APP_DIR/backend" "$APP_DIR/frontend" /var/backups/kpa
chown postgres:postgres /var/backups/kpa
chmod 750 /var/backups/kpa
# Evidence files: readable only by the application's service account.
EVIDENCE_DIR=/var/lib/kpa/evidence
mkdir -p "$EVIDENCE_DIR" /var/lib/kpa/backups
chown -R kpa:kpa /var/lib/kpa
chmod 750 /var/lib/kpa "$EVIDENCE_DIR" /var/lib/kpa/backups

echo "==> Copying application files"
rsync -a --delete --exclude '.env' --exclude '__pycache__' "$PKG_DIR/backend/" "$APP_DIR/backend/"
rsync -a --delete "$PKG_DIR/frontend/" "$APP_DIR/frontend/"

echo "==> Installing Python dependencies"
if [[ ! -x "$APP_DIR/venv/bin/python" ]]; then
  "$PYTHON" -m venv "$APP_DIR/venv"
fi
"$APP_DIR/venv/bin/pip" install --quiet --upgrade pip
if ! "$APP_DIR/venv/bin/pip" install --quiet -r "$APP_DIR/backend/requirements.lock.txt" "gunicorn>=23,<24"; then
  echo "    Pinned versions are not available for this Python; using the allowed ranges instead"
  "$APP_DIR/venv/bin/pip" install --quiet -r "$APP_DIR/backend/requirements.txt"
fi

echo "==> Preparing PostgreSQL"
systemctl enable --now postgresql
FIRST_INSTALL=0
if [[ ! -f "$ENV_FILE" ]]; then
  FIRST_INSTALL=1
  OWNER_PASSWORD="$(random_password)"
  APP_PASSWORD="$(random_password)"
  JWT_SECRET="$(random_secret 48)"
else
  OWNER_PASSWORD="$(grep -E '^# OWNER_DATABASE_PASSWORD=' "$ENV_FILE" | cut -d= -f2-)"
  APP_PASSWORD=""
fi

psql_admin() { sudo -u postgres psql -v ON_ERROR_STOP=1 --quiet "$@"; }

if [[ $FIRST_INSTALL -eq 1 ]]; then
  psql_admin <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$DB_OWNER') THEN
    CREATE ROLE $DB_OWNER LOGIN PASSWORD '$OWNER_PASSWORD';
  ELSE
    ALTER ROLE $DB_OWNER LOGIN PASSWORD '$OWNER_PASSWORD';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$DB_APP') THEN
    CREATE ROLE $DB_APP LOGIN PASSWORD '$APP_PASSWORD';
  ELSE
    ALTER ROLE $DB_APP LOGIN PASSWORD '$APP_PASSWORD';
  END IF;
END
\$\$;
SQL
  if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname = '$DB_NAME'" | grep -q 1; then
    sudo -u postgres createdb --owner "$DB_OWNER" --encoding UTF8 --template template0 "$DB_NAME"
  fi
fi

# Browser addresses allowed to sign in: the server's name and every LAN address.
ORIGINS=()
add_origin() {
  local host="$1" suffix=""
  [[ "$HTTP_PORT" != "80" ]] && suffix=":$HTTP_PORT"
  ORIGINS+=("\"http://$host$suffix\"")
}
add_origin "$(hostname)"
add_origin "$(hostname).local"
FQDN="$(hostname -f 2>/dev/null || true)"
[[ -n "$FQDN" && "$FQDN" != "$(hostname)" ]] && add_origin "$FQDN"
for ip in $(hostname -I); do
  [[ "$ip" == *:* ]] || add_origin "$ip"
done
add_origin localhost
if [[ -n "${KPA_EXTRA_ORIGINS:-}" ]]; then
  IFS=',' read -ra EXTRA <<<"$KPA_EXTRA_ORIGINS"
  for origin in "${EXTRA[@]}"; do ORIGINS+=("\"${origin// /}\""); done
fi
ORIGIN_JSON="[$(IFS=,; echo "${ORIGINS[*]}")]"
PRIMARY_URL="http://$(hostname)"
[[ "$HTTP_PORT" != "80" ]] && PRIMARY_URL="$PRIMARY_URL:$HTTP_PORT"

if [[ $FIRST_INSTALL -eq 1 ]]; then
  cat >"$ENV_FILE" <<ENV
# Employee KPA Management - server configuration. Keep this file private.
DATABASE_URL=postgresql+psycopg://$DB_APP:$APP_PASSWORD@127.0.0.1:5432/$DB_NAME
JWT_SECRET=$JWT_SECRET
# The LAN site is served over plain HTTP. Set true once HTTPS is in front of it.
COOKIE_SECURE=false
CORS_ORIGINS=$ORIGIN_JSON
FRONTEND_URL=$PRIMARY_URL
ADMIN_LOGIN_EMAIL=$ADMIN_EMAIL
API_DOCS=false
# Used only by install.sh for database migrations (not read by the application).
# OWNER_DATABASE_PASSWORD=$OWNER_PASSWORD
ENV
else
  # Keep secrets; refresh the allowed browser addresses in case the server's IP changed.
  sed -i -e "s|^CORS_ORIGINS=.*|CORS_ORIGINS=$ORIGIN_JSON|" -e "s|^FRONTEND_URL=.*|FRONTEND_URL=$PRIMARY_URL|" "$ENV_FILE"
fi
grep -q '^EVIDENCE_DIR=' "$ENV_FILE" || echo "EVIDENCE_DIR=$EVIDENCE_DIR" >>"$ENV_FILE"
chown kpa:kpa "$ENV_FILE"
chmod 600 "$ENV_FILE"
chown -R kpa:kpa "$APP_DIR/backend" "$APP_DIR/venv"
chown -R root:root "$APP_DIR/frontend"
chmod -R a+rX "$APP_DIR/frontend"

if [[ $FIRST_INSTALL -eq 0 ]]; then
  # A full copy of the database before this update changes it (kept with the nightly backups).
  echo "==> Backing up the database before the update"
  PRE_DUMP="/var/backups/kpa/kpa-pre-update-$(date +%Y%m%d-%H%M%S).dump"
  sudo -u postgres pg_dump --format=custom --file="$PRE_DUMP" "$DB_NAME"
  sudo -u postgres pg_restore --list "$PRE_DUMP" >/dev/null
  echo "    Saved $PRE_DUMP"
fi

echo "==> Applying database migrations"
OWNER_URL="postgresql+psycopg://$DB_OWNER:$OWNER_PASSWORD@127.0.0.1:5432/$DB_NAME"
run_as_owner() {
  (cd "$APP_DIR/backend" && sudo -u kpa env DATABASE_URL="$OWNER_URL" "$@")
}
run_as_owner "$APP_DIR/venv/bin/python" -m alembic upgrade head

echo "==> Granting the application its restricted database rights"
# Fed through stdin: the postgres user cannot read files inside another user's home folder.
sudo -u postgres psql -v ON_ERROR_STOP=1 --quiet -d "$DB_NAME" <"$PKG_DIR/grants.sql"

echo "==> Moving evidence files from the database to $EVIDENCE_DIR"
# Runs with the application's own (restricted) database account; safe to repeat.
(cd "$APP_DIR/backend" && sudo -u kpa "$APP_DIR/venv/bin/python" -m app.tools.move_evidence)

echo "==> Copying KPA Target Sheet values to employees' monthly targets"
(cd "$APP_DIR/backend" && sudo -u kpa "$APP_DIR/venv/bin/python" -m app.tools.sheet_targets) || echo "    (skipped: see the message above)"

# The marker (not the .env file) decides this, so an install that stopped part-way
# still gets its administrator on the next run.
if [[ ! -f "$APP_DIR/.admin-created" ]]; then
  echo "==> Creating the first administrator"
  ADMIN_PASSWORD="$(random_secret 12)!aA1"
  run_as_owner env SEED_ADMIN_EMAIL="$ADMIN_EMAIL" SEED_ADMIN_PASSWORD="$ADMIN_PASSWORD" "$APP_DIR/venv/bin/python" -m app.seed
  install -m 600 /dev/null "$SECRETS_FILE"
  cat >"$SECRETS_FILE" <<TXT
Employee KPA Management - first administrator
URL:      $PRIMARY_URL
Username: Admin   (or $ADMIN_EMAIL)
Password: $ADMIN_PASSWORD

Sign in, open the account menu and choose Change password, then delete this file.
TXT
  touch "$APP_DIR/.admin-created"
  ADMIN_CREATED=1
else
  ADMIN_CREATED=0
  run_as_owner "$APP_DIR/venv/bin/python" -c "
from app.db.session import SessionLocal
from app.services.performance_seed import initialize
with SessionLocal() as db:
    initialize(db); db.commit()
"
fi

echo "==> Installing the backend service"
sed "s/__BACKEND_PORT__/$BACKEND_PORT/" "$PKG_DIR/kpa-backend.service" >/etc/systemd/system/kpa-backend.service
chmod 644 /etc/systemd/system/kpa-backend.service
systemctl daemon-reload
systemctl enable kpa-backend >/dev/null
systemctl restart kpa-backend

echo "==> Configuring nginx"
sed -e "s/__HTTP_PORT__/$HTTP_PORT/" -e "s/__BACKEND_PORT__/$BACKEND_PORT/" "$PKG_DIR/nginx-kpa.conf" >/etc/nginx/sites-available/kpa
ln -sf /etc/nginx/sites-available/kpa /etc/nginx/sites-enabled/kpa
# nginx's stock placeholder page claims port 80. When another application owns that
# port, nginx cannot start at all until the placeholder is switched off. It is only
# removed when it is the untouched stock file and nginx is not currently serving anything.
DEFAULT_SITE=/etc/nginx/sites-enabled/default
if [[ -e "$DEFAULT_SITE" ]] && ! systemctl is-active --quiet nginx \
  && grep -q 'root /var/www/html;' "$DEFAULT_SITE" && { [[ $NGINX_NEW -eq 1 ]] || port_in_use 80; }; then
  rm -f "$DEFAULT_SITE"
fi
nginx -t
systemctl enable nginx >/dev/null
if systemctl is-active --quiet nginx; then
  systemctl reload nginx
else
  systemctl start nginx
fi

if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow "$HTTP_PORT/tcp" >/dev/null
fi

echo "==> Scheduling the nightly database backup"
install -m 755 "$PKG_DIR/kpa-backup.sh" /usr/local/bin/kpa-backup
cat >/etc/cron.d/kpa-backup <<CRON
# Employee KPA Management: database backup (kept 30 days) and evidence-folder copy, nightly at 01:30.
30 1 * * * root /usr/local/bin/kpa-backup >/dev/null 2>&1
CRON
chmod 644 /etc/cron.d/kpa-backup
# Seal new audit-log entries into the tamper-evident hash chain every 15 minutes.
cat >/etc/cron.d/kpa-audit-seal <<CRON
*/15 * * * * kpa cd $APP_DIR/backend && $APP_DIR/venv/bin/python -m app.tools.seal_audit >/dev/null 2>&1
CRON
chmod 644 /etc/cron.d/kpa-audit-seal
# Evidence backup ZIPs: expire download links and remove files after retention, hourly.
cat >/etc/cron.d/kpa-backup-cleanup <<CRON
5 * * * * kpa cd $APP_DIR/backend && $APP_DIR/venv/bin/python -m app.tools.cleanup_backups >/dev/null 2>&1
CRON
chmod 644 /etc/cron.d/kpa-backup-cleanup
(cd "$APP_DIR/backend" && sudo -u kpa "$APP_DIR/venv/bin/python" -m app.tools.seal_audit)

echo "==> Checking the application"
READY=0
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:$HTTP_PORT/health/ready" >/dev/null 2>&1; then READY=1; break; fi
  sleep 1
done
if [[ $READY -ne 1 ]]; then
  echo "The application did not become ready. Check: journalctl -u kpa-backend -n 50" >&2
  exit 1
fi

# Refresh an already configured auto-deployer from the checkout after a successful installation.
# Rename the script atomically because the previous version may currently be running.
AUTO_REPO=/var/lib/kpa-autodeploy/repo/deploy/autodeploy
if [[ -d /opt/kpa-autodeploy && -f /etc/systemd/system/kpa-autodeploy.timer && -f "$AUTO_REPO/kpa-autodeploy.timer" && -f "$AUTO_REPO/kpa-autodeploy.sh" ]]; then
  install -m 755 "$AUTO_REPO/kpa-autodeploy.sh" /opt/kpa-autodeploy/kpa-autodeploy.sh.new
  mv -f /opt/kpa-autodeploy/kpa-autodeploy.sh.new /opt/kpa-autodeploy/kpa-autodeploy.sh
  if ! cmp -s "$AUTO_REPO/kpa-autodeploy.timer" /etc/systemd/system/kpa-autodeploy.timer; then
    install -m 644 "$AUTO_REPO/kpa-autodeploy.timer" /etc/systemd/system/kpa-autodeploy.timer
    systemctl daemon-reload
    systemctl restart kpa-autodeploy.timer
  fi
fi

echo
echo "Integrated Project Management & Performance is running."
echo "Open from any PC on the LAN:"
for origin in "${ORIGINS[@]}"; do echo "    ${origin//\"/}"; done
if [[ $ADMIN_CREATED -eq 1 ]]; then
  echo
  echo "First administrator sign-in details were saved to $SECRETS_FILE"
  echo "Read them with:  sudo cat $SECRETS_FILE"
fi

# Demo data report (2026-11-20): shows what cleanup-demo.sh --apply would delete. Deletes nothing.
echo
echo "==> Demo data report (nothing is deleted here)"
(cd "$APP_DIR/backend" && sudo -u kpa env DATABASE_URL="$OWNER_URL" "$APP_DIR/venv/bin/python" -m app.cleanup_demo) || echo "(demo report failed; the installation itself is complete)"
