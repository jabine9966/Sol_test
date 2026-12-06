from __future__ import annotations

import argparse
import json

from .config import Settings
from .pipeline import run_once


def main() -> None:
    parser = argparse.ArgumentParser(description="SOLUSDT options evidence-first research")
    parser.add_argument("command", choices=["run"], help="run one manual collection and backfill cycle")
    args = parser.parse_args()
    if args.command == "run":
        result = run_once(Settings.from_env())
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
