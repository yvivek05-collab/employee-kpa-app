#!/usr/bin/env bash
# Auto-deploy for pkn-server: every 5 minutes (kpa-autodeploy.timer) fetch the GitHub repository.
# When the branch has a new commit: build the frontend, assemble the same package that
# scripts/build_ubuntu_package.ps1 makes, and run deploy/ubuntu/install.sh (which backs up the
# database first and applies migrations). A commit that fails to build or install is not retried
# until a newer commit arrives. Log: /var/log/kpa-autodeploy.log
set -euo pipefail

BASE=/var/lib/kpa-autodeploy
REPO="$BASE/repo"
BRANCH="${KPA_BRANCH:-main}"
NODE_DIR=/opt/kpa-node
export PATH="$NODE_DIR/bin:$PATH"
export GIT_SSH_COMMAND="ssh -i /root/.ssh/kpa_github_deploy -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"

exec 9>"$BASE/lock"
flock -n 9 || { echo "$(date '+%F %T') another run is still busy"; exit 0; }

log() { echo "$(date '+%F %T') $*"; }

git -C "$REPO" fetch --quiet origin "$BRANCH"
NEW=$(git -C "$REPO" rev-parse "origin/$BRANCH")
DONE=$(cat "$BASE/deployed" 2>/dev/null || true)
FAILED=$(cat "$BASE/failed" 2>/dev/null || true)
if [[ "$NEW" == "$DONE" || "$NEW" == "$FAILED" ]]; then
  exit 0
fi

log "New commit $NEW ($(git -C "$REPO" log -1 --format='%an: %s' "$NEW")) - deploying"
fail() { echo "$NEW" >"$BASE/failed"; log "FAILED at: $1 (commit $NEW). Push a fix; it will be tried on the next run."; exit 1; }

git -C "$REPO" reset --quiet --hard "$NEW"
git -C "$REPO" clean -fdq -e frontend/node_modules

log "Building the frontend"
( cd "$REPO/frontend" && npm ci --no-audit --no-fund --loglevel=error && npm run build ) || fail "frontend build"

log "Assembling the package"
STAGE="$BASE/kpa-deploy"
rm -rf "$STAGE" && mkdir -p "$STAGE/backend"
cp -r "$REPO/deploy/ubuntu/." "$STAGE/"
cp -r "$REPO/frontend/dist" "$STAGE/frontend"
for item in app migrations alembic.ini requirements.lock.txt requirements.txt; do
  cp -r "$REPO/backend/$item" "$STAGE/backend/"
done
find "$STAGE" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$STAGE" -maxdepth 1 -type f \( -name '*.sh' -o -name '*.sql' -o -name '*.service' -o -name '*.conf' \) -exec sed -i 's/\r$//' {} +

log "Installing"
bash "$STAGE/install.sh" || fail "install.sh"

echo "$NEW" >"$BASE/deployed"
rm -f "$BASE/failed"
log "Deployed $NEW"
