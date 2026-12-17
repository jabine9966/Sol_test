#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
LOCK="${DIR}/.collector.lock"
exec 9>"$LOCK"
if ! flock -n 9; then
  echo "Another collector run is in progress; skipping this cycle."
  exit 0
fi
cd "$DIR"
if [ -f .env ]; then set -a; . ./.env; set +a; fi
: "${REPO_DIR:?Set REPO_DIR in .env}"
"$DIR/.venv/bin/python" "$DIR/collector.py"

# Publish the latest snapshot to GitHub on every 5-minute collection cycle,
# so data is always fresh before the light-server GitHub Actions trigger
# (Beijing time 04/19/34/49).
"$DIR/upload_latest.sh"
