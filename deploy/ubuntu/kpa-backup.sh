#!/usr/bin/env bash
# Nightly backup of Employee KPA Management. Runs as root from /etc/cron.d/kpa-backup.
#  * Database: custom-format dump made by the postgres user, verified, kept 30 days.
#    Restore into an empty database with:
#      sudo -u postgres pg_restore --no-owner --role=kpa_owner -d kpa /var/backups/kpa/<file>.dump
#  * Evidence files: /var/lib/kpa/evidence is copied to /var/backups/kpa/evidence (a mirror of
#    the current files; a file an administrator deleted permanently leaves the copy too).
#    Restore with: rsync -a /var/backups/kpa/evidence/ /var/lib/kpa/evidence/ && chown -R kpa:kpa /var/lib/kpa
set -euo pipefail
DIR=/var/backups/kpa
STAMP="$(date +%Y%m%d-%H%M%S)"
FILE="$DIR/kpa-$STAMP.dump"
runuser -u postgres -- pg_dump --format=custom --file="$FILE" kpa
runuser -u postgres -- pg_restore --list "$FILE" >/dev/null
sha256sum "$FILE" >"$FILE.sha256"
chown postgres:postgres "$FILE.sha256"
find "$DIR" -name 'kpa-*.dump*' -mtime +30 -delete
if [[ -d /var/lib/kpa/evidence ]]; then
  mkdir -p "$DIR/evidence"
  rsync -a --delete --exclude 'tmp/' /var/lib/kpa/evidence/ "$DIR/evidence/"
fi
