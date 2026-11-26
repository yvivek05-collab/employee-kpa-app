#!/usr/bin/env bash
# Demo / test data cleanup (2026-11-20).
#   pkexec bash ~/kpa-deploy/cleanup-demo.sh           -> report only (nothing is deleted)
#   pkexec bash ~/kpa-deploy/cleanup-demo.sh --apply   -> delete what the report lists
# A record is "demo" when its name / code / title / e-mail / file name contains DEMO (not "demolition",
# not a project number). It is deleted with everything that depends on it; optional links to it are
# cleared. The company itself and the audit log are never touched. Read the report before --apply.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run with pkexec (or sudo)."; exit 1; }
APP_DIR=/opt/kpa
ENV_FILE="$APP_DIR/backend/.env"
OWNER_PASSWORD="$(grep -E '^# OWNER_DATABASE_PASSWORD=' "$ENV_FILE" | cut -d= -f2-)"
[[ -n "$OWNER_PASSWORD" ]] || { echo "Owner database password not found in $ENV_FILE"; exit 1; }
OWNER_URL="postgresql+psycopg://kpa_owner:$OWNER_PASSWORD@127.0.0.1:5432/kpa"
if [[ "${1:-}" == "--apply" ]]; then
  echo "==> Backing up the database first"
  mkdir -p /var/backups/kpa
  sudo -u postgres pg_dump -Fc kpa >"/var/backups/kpa/before-demo-cleanup-$(date +%Y%m%d-%H%M%S).dump"
  systemctl stop kpa-backend
fi
(cd "$APP_DIR/backend" && sudo -u kpa env DATABASE_URL="$OWNER_URL" "$APP_DIR/venv/bin/python" -m app.cleanup_demo "$@")
if [[ "${1:-}" == "--apply" ]]; then
  systemctl start kpa-backend
  echo "==> Done. The application is running again."
fi
