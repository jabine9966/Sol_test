"""Rolling temporary derivative snapshots for multi-window changes."""
from __future__ import annotations
import json
import os
import tempfile
import time
from typing import Any
from .config import TEMP_DATA_DIR
from .storage import ensure_dirs

HISTORY_PATH = TEMP_DATA_DIR / "derivatives_history.jsonl"
KEEP_HOURS = 24
MAX_SAMPLES = 3000
WINDOWS_MINUTES = {"5m": 5, "15m": 15, "30m": 30, "1H": 60, "2H": 120}
TOLERANCE_MINUTES = {"5m": 2, "15m": 4, "30m": 8, "1H": 15, "2H": 30}

def _latest_value(items: list[dict[str, Any]], key: str) -> float | None:
    if not items:
        return None
    try:
        value = items[0].get(key)
        return float(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None

def _latest_ts(items: list[dict[str, Any]]) -> int | None:
    if not items:
        return None
    try:
        return int(items[0].get("ts")) if items[0].get("ts") else None
    except (TypeError, ValueError):
        return None

def _write_history_atomic(lines: list[dict[str, Any]]) -> None:
    ensure_dirs()
    fd, temp_name = tempfile.mkstemp(prefix="derivatives_history.", suffix=".tmp", dir=str(TEMP_DATA_DIR))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in lines))
        os.replace(temp_name, HISTORY_PATH)
    finally:
        if os.path.exists(temp_name):
            os.unlink(temp_name)

def append_derivatives_sample(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    ensure_dirs()
    ticker, funding, oi = snapshot.get("ticker", []), snapshot.get("funding_rate", []), snapshot.get("open_interest", [])
    sample = {
        "observed_at_ms": int(time.time() * 1000),
        "price": _latest_value(ticker, "last"), "price_ts": _latest_ts(ticker),
        "funding_rate": _latest_value(funding, "fundingRate"), "funding_ts": _latest_ts(funding),
        "oi_contracts": _latest_value(oi, "oi"), "oi_coin": _latest_value(oi, "oiCcy"),
        "oi_usd": _latest_value(oi, "oiUsd"), "oi_ts": _latest_ts(oi),
    }
    old: list[dict[str, Any]] = []
    if HISTORY_PATH.exists():
        for line in HISTORY_PATH.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                if isinstance(item, dict):
                    old.append(item)
            except json.JSONDecodeError:
                continue
    cutoff = sample["observed_at_ms"] - KEEP_HOURS * 3600 * 1000
    old = sorted((x for x in old if int(x.get("observed_at_ms", 0)) >= cutoff),
                 key=lambda x: int(x.get("observed_at_ms", 0)))
    if old and sample["observed_at_ms"] - int(old[-1].get("observed_at_ms", 0)) < 10_000:
        old[-1] = sample
    else:
        old.append(sample)
    old = old[-MAX_SAMPLES:]
    _write_history_atomic(old)
    return old

def summarize_derivative_windows(history: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if not history:
        return {name: {"status": "insufficient_history"} for name in WINDOWS_MINUTES}
    history = sorted(history, key=lambda x: int(x.get("observed_at_ms", 0)))
    latest = history[-1]
    latest_obs = int(latest["observed_at_ms"])
    summaries: dict[str, dict[str, Any]] = {}
    freshness_ms = {"price": 90_000, "funding_rate": 10 * 60_000,
                    "oi_contracts": 10 * 60_000, "oi_coin": 10 * 60_000, "oi_usd": 10 * 60_000}
    ts_keys = {"price": "price_ts", "funding_rate": "funding_ts",
               "oi_contracts": "oi_ts", "oi_coin": "oi_ts", "oi_usd": "oi_ts"}
    for name, minutes in WINDOWS_MINUTES.items():
        target = latest_obs - minutes * 60_000
        tolerance = TOLERANCE_MINUTES[name] * 60_000
        candidates = [x for x in history[:-1] if abs(int(x.get("observed_at_ms", 0)) - target) <= tolerance]
        if not candidates:
            summaries[name] = {"status": "insufficient_history"}
            continue
        reference = min(candidates, key=lambda x: abs(int(x["observed_at_ms"]) - target))
        row: dict[str, Any] = {"status": "ok", "reference_ts": reference.get("observed_at_ms")}
        for metric in ("price", "funding_rate", "oi_contracts", "oi_coin", "oi_usd"):
            current, previous = latest.get(metric), reference.get(metric)
            ts_key = ts_keys[metric]
            current_ts, previous_ts = latest.get(ts_key), reference.get(ts_key)
            freshness = freshness_ms[metric]
            if (current is None or previous is None or current_ts is None or previous_ts is None
                    or latest_obs - int(current_ts) > freshness
                    or int(reference.get("observed_at_ms", 0)) - int(previous_ts) > freshness
                    or int(current_ts) <= int(previous_ts)):
                continue
            row[metric + "_change_abs"] = float(current) - float(previous)
            if float(previous) != 0:
                row[metric + "_change_pct"] = (float(current) / float(previous) - 1.0) * 100
        summaries[name] = row
    return summaries
