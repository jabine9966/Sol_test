"""Rolling, temporary derivative snapshots for multi-window change summaries."""
from __future__ import annotations
import json
import time
from pathlib import Path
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
        val = items[0].get(key)
        return float(val) if val not in (None, "") else None
    except (TypeError, ValueError):
        return None

def append_derivatives_sample(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    ensure_dirs()
    ticker = snapshot.get("ticker", [])
    funding = snapshot.get("funding_rate", [])
    oi = snapshot.get("open_interest", [])
    sample = {
        "observed_at_ms": int(time.time() * 1000),
        "price": _latest_value(ticker, "last"),
        "funding_rate": _latest_value(funding, "fundingRate"),
        "oi_contracts": _latest_value(oi, "oi"),
        "oi_coin": _latest_value(oi, "oiCcy"),
        "oi_usd": _latest_value(oi, "oiUsd"),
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
    old = [x for x in old if int(x.get("observed_at_ms", 0)) >= cutoff]
    # Avoid duplicate samples if repeated manual runs happen within a few seconds.
    if old and sample["observed_at_ms"] - int(old[-1].get("observed_at_ms", 0)) < 10_000:
        old[-1] = sample
    else:
        old.append(sample)
    old = old[-MAX_SAMPLES:]
    HISTORY_PATH.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in old), encoding="utf-8")
    return old

def summarize_derivative_windows(history: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if not history:
        return {name: {"status": "insufficient_history"} for name in WINDOWS_MINUTES}
    history = sorted(history, key=lambda x: int(x.get("observed_at_ms", 0)))
    latest = history[-1]
    latest_ts = int(latest["observed_at_ms"])
    summaries: dict[str, dict[str, Any]] = {}
    for name, minutes in WINDOWS_MINUTES.items():
        target = latest_ts - minutes * 60_000
        tol = TOLERANCE_MINUTES[name] * 60_000
        candidates = [x for x in history[:-1] if abs(int(x.get("observed_at_ms", 0)) - target) <= tol]
        if not candidates:
            summaries[name] = {"status": "insufficient_history"}
            continue
        reference = min(candidates, key=lambda x: abs(int(x["observed_at_ms"]) - target))
        row: dict[str, Any] = {"status": "ok", "reference_ts": reference.get("observed_at_ms")}
        for metric in ("price", "funding_rate", "oi_contracts", "oi_coin", "oi_usd"):
            cur, prev = latest.get(metric), reference.get(metric)
            if cur is not None and prev is not None and float(prev) != 0:
                row[metric + "_change_pct"] = (float(cur) / float(prev) - 1.0) * 100
            elif cur is not None and prev is not None:
                row[metric + "_change_abs"] = float(cur) - float(prev)
        summaries[name] = row
    return summaries
