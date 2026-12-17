#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
if [ -f .env ]; then set -a; . ./.env; set +a; fi
: "${REPO_DIR:?Set REPO_DIR in .env}"
"$DIR/.venv/bin/python" "$DIR/collector.py"

# Collect every 5 minutes, but publish to GitHub only every 15 minutes.
# This keeps Git history from receiving 288 snapshot commits per day.
MINUTE="$(TZ=Asia/Shanghai date +%M)"
case "$MINUTE" in
  00|15|30|45)
    "$DIR/upload_latest.sh"
    ;;
  *)
    echo "Collection succeeded; GitHub upload deferred until the next 15-minute boundary."
    ;;
esac
