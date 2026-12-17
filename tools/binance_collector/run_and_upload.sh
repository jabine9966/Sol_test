#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
if [ -f .env ]; then set -a; . ./.env; set +a; fi
: "${REPO_DIR:?Set REPO_DIR in .env}"
"$DIR/.venv/bin/python" "$DIR/collector.py"
# Only publish a fully successful collection.
"$DIR/upload_latest.sh"
