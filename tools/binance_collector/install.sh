#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 - <<'PY'
import sys
if sys.version_info < (3,10):
    raise SystemExit("Python 3.10+ is required")
print("Python", sys.version.split()[0])
PY
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
if [ -f requirements.txt ] && [ -s requirements.txt ]; then pip install -r requirements.txt; fi
chmod +x run_once.sh run_and_upload.sh upload_latest.sh setup_scheduler.sh collector.py
echo "Install complete. Copy .env.example to .env and set REPO_DIR."
