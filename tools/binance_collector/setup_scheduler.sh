#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
[ -x "$DIR/.venv/bin/python" ] || { echo "Run: bash install.sh"; exit 1; }
mkdir -p "$DIR/logs"
CRON_LINE="*/5 * * * * /bin/bash '$DIR/run_and_upload.sh' >> '$DIR/logs/collector.log' 2>&1"
( crontab -l 2>/dev/null | grep -vF "$DIR/run_and_upload.sh" || true; echo "$CRON_LINE" ) | crontab -
echo "Installed every-5-minute collector+upload cron entry."
echo "Check host timezone: timedatectl"
