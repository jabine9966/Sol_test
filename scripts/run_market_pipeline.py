#!/usr/bin/env python3
"""Server-triggered entry point for the SOL market analysis pipeline.

The dispatcher is fail-closed: it never marks a run successful unless the
external data gateways and protected Supabase credentials are configured.
"""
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
            datetime.fromisoformat(args.requested_at.replace("Z", "+00:00"))
        except ValueError:
            print("ERROR: requested_at must be an ISO-8601 timestamp.", file=sys.stderr)
            return 2

    event = {
        "status": "preflight_started",
        "task_type": args.task_type,
        "task_slot": args.task_slot,
        "requested_at": args.requested_at or None,
        "runner_started_at": datetime.now(timezone.utc).isoformat(),
        "repository": "jabine9966/Sol_test",
        "branch": "main",
    }
    print(json.dumps(event, ensure_ascii=False, indent=2))

    settings = Settings()
    missing = settings.missing_for_task(args.task_type)
    if missing:
        print(
            "BLOCKED: required GitHub Actions secrets are not configured: "
            + ", ".join(missing),
            file=sys.stderr,
        )
        print(
            "See src/sol_market/providers/contracts.md for the required "
            "gateway API contract. No market data or trade signal was fabricated.",
            file=sys.stderr,
        )
        return 4

    print(
        "BLOCKED: credentials are present, but provider and persistence adapters "
        "must pass integration checks before this task can be marked successful.",
        file=sys.stderr,
    )
    return 5


if __name__ == "__main__":
    raise SystemExit(main())
