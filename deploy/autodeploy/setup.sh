#!/usr/bin/env bash
# One-time setup of GitHub auto-deploy on pkn-server. Run as root (pkexec / sudo):
#   bash setup.sh key                       -> creates a read-only deploy key and prints the public key
#                                              (add it in GitHub: repo > Settings > Deploy keys, no write access)
#   bash setup.sh enable git@github.com:OWNER/REPO.git [branch]
#                                           -> clones, installs Node 22 for the frontend build and starts the
#                                              5-minute timer. The commit already running is marked deployed.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE=/var/lib/kpa-autodeploy
KEY=/root/.ssh/kpa_github_deploy
NODE_VERSION=v22.23.4

case "${1:-}" in
key)
  mkdir -p /root/.ssh && chmod 700 /root/.ssh
  [[ -f "$KEY" ]] || ssh-keygen -q -t ed25519 -N '' -C "pkn-server-kpa-autodeploy" -f "$KEY"
  echo "Deploy key (add to GitHub > repository > Settings > Deploy keys, leave 'Allow write access' OFF):"
  cat "$KEY.pub"
  ;;
enable)
  URL="${2:?repository SSH URL, e.g. git@github.com:OWNER/REPO.git}"
  BRANCH="${3:-main}"
  apt-get install -y -qq git >/dev/null
  if [[ ! -x /opt/kpa-node/bin/node ]] || [[ "$(/opt/kpa-node/bin/node -v)" != "$NODE_VERSION" ]]; then
    echo "==> Installing Node.js $NODE_VERSION (frontend build)"
    tmp=$(mktemp -d)
    f="node-$NODE_VERSION-linux-x64.tar.xz"
    curl -fsSL "https://nodejs.org/dist/$NODE_VERSION/$f" -o "$tmp/$f"
    curl -fsSL "https://nodejs.org/dist/$NODE_VERSION/SHASUMS256.txt" -o "$tmp/SHASUMS256.txt"
    (cd "$tmp" && grep " $f\$" SHASUMS256.txt | sha256sum -c -)
    rm -rf /opt/kpa-node && mkdir -p /opt/kpa-node
    tar -xJf "$tmp/$f" -C /opt/kpa-node --strip-components=1
    rm -rf "$tmp"
  fi
  mkdir -p "$BASE"
  export GIT_SSH_COMMAND="ssh -i $KEY -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
  if [[ ! -d "$BASE/repo/.git" ]]; then
    git clone --quiet --branch "$BRANCH" "$URL" "$BASE/repo"
  fi
  git -C "$BASE/repo" rev-parse HEAD >"$BASE/deployed"   # already running on the server
  install -d /opt/kpa-autodeploy
  install -m 755 "$HERE/kpa-autodeploy.sh" /opt/kpa-autodeploy/kpa-autodeploy.sh
  sed "s|^ExecStart=.*|Environment=KPA_BRANCH=$BRANCH\nExecStart=/opt/kpa-autodeploy/kpa-autodeploy.sh|" \
    "$HERE/kpa-autodeploy.service" >/etc/systemd/system/kpa-autodeploy.service
  install -m 644 "$HERE/kpa-autodeploy.timer" /etc/systemd/system/kpa-autodeploy.timer
  systemctl daemon-reload
  systemctl enable --now kpa-autodeploy.timer
  echo "Auto-deploy is on: checks $URL ($BRANCH) every 5 minutes. Log: /var/log/kpa-autodeploy.log"
  systemctl list-timers kpa-autodeploy.timer --no-pager
  ;;
*)
  echo "usage: bash setup.sh key | enable <git@github.com:OWNER/REPO.git> [branch]"; exit 2 ;;
esac
