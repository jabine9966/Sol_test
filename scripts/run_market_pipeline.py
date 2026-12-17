#!/usr/bin/env python3
"""Server-triggered SOL market ingestion and deterministic report generation."""
from __future__ import annotations
import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sol_market.config import Settings  # noqa: E402
from sol_market.ingestion import run_ingestion  # noqa: E402
from sol_market.report import generate_market_report  # noqa: E402

TASK_TYPES = {"full_analysis", "data_refresh", "whale_scan", "report_only"}
SLOT_RE = re.compile(r"^[A-Za-z0-9._:+-]{6,80}$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-type", required=True, choices=sorted(TASK_TYPES))
    parser.add_argument("--task-slot", required=True)
    parser.add_argument("--requested-at", default="")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not SLOT_RE.fullmatch(args.task_slot):
        print("ERROR: invalid task_slot; use a stable unique slot identifier.", file=sys.stderr)
        return 2
    if args.requested_at:
        try:
            parsed = datetime.fromisoformat(args.requested_at.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("timezone required")
        except ValueError:
            print("ERROR: requested_at must be an ISO-8601 timestamp with timezone.", file=sys.stderr)
            return 2

    settings = Settings()
    missing = settings.missing_for_task(args.task_type)
    if missing:
        print("BLOCKED: required GitHub Actions secrets are not configured: " + ", ".join(missing), file=sys.stderr)
        return 4

    event = {
        "status": "pipeline_started", "task_type": args.task_type, "task_slot": args.task_slot,
        "requested_at": args.requested_at or None, "runner_started_at": datetime.now(timezone.utc).isoformat(),
        "repository": "jabine9966/Sol_test", "branch": "main", "market_data_provider": "QwenPaw Binance snapshots",
    }
    print(json.dumps(event, ensure_ascii=False, indent=2))
    try:
        result = run_ingestion(settings, args.task_type, args.task_slot)
        if args.task_type in {"full_analysis", "report_only"}:
            report_result = generate_market_report(settings, args.task_slot, result)
            result["report"] = report_result
    except Exception as exc:
        print(f"PIPELINE_FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 6
    print(json.dumps({"status": "pipeline_completed", **result}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
