#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/.venv/bin/python"
[ -x "$PY" ] || { echo "Run ./install.sh first"; exit 1; }
mkdir -p "$DIR/logs"
CRON_LINE="*/5 * * * * cd '$DIR' && [ ! -f .env ] || (set -a; . '$DIR/.env'; set +a; '$PY' '$DIR/collector.py' >> '$DIR/logs/collector.log' 2>&1)"
( crontab -l 2>/dev/null | grep -vF "$DIR/collector.py" || true; echo "$CRON_LINE" ) | crontab -
echo "Installed every-5-minute cron entry. Verify timezone with: timedatectl"
