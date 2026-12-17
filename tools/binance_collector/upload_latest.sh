#!/usr/bin/env bash
# Optional helper: commit only latest snapshot files to main.
set -euo pipefail
cd "${REPO_DIR:?Set REPO_DIR}"
git checkout main
git pull --ff-only origin main
git add data/binance/latest/*.json
if git diff --cached --quiet; then echo "No snapshot changes"; exit 0; fi
git commit -m "Update latest Binance SOLUSDT snapshots"
git push origin main
