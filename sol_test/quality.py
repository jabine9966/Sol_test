"""Snapshot quality checks before indicators or strategy processing."""
from __future__ import annotations
import time
from typing import Any
from .config import TIMEFRAMES

TF_MS = {"5m": 300_000, "15m": 900_000, "30m": 1_800_000, "1H": 3_600_000, "2H": 7_200_000}

def validate_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    now_ms = int(time.time() * 1000)
    candles = snapshot.get("candles", {})
    for tf in TIMEFRAMES:
        rows = candles.get(tf, [])
        if not rows:
            errors.append(f"{tf}: candle dataset empty")
            continue
        confirmed = [r for r in rows if r.get("confirmed")]
        if not confirmed:
            errors.append(f"{tf}: no closed candles available")
            continue
        if len(confirmed) < 35:
            warnings.append(f"{tf}: only {len(confirmed)} closed bars; some indicators unavailable")
        expected = TF_MS[tf]
        latest = confirmed[-1]
        latest_close_ms = int(latest["ts"]) + expected
        age_ms = now_ms - latest_close_ms
        max_age = max(expected * 2, 10 * 60_000)
        if age_ms > max_age:
            errors.append(f"{tf}: latest closed candle too stale ({age_ms//60000} min)")
        duplicate_ts = len({int(x["ts"]) for x in confirmed}) != len(confirmed)
        if duplicate_ts:
            errors.append(f"{tf}: duplicate candle timestamps")
        bad_ohlc = any(
            float(x["high"]) < max(float(x["open"]), float(x["close"])) or
            float(x["low"]) > min(float(x["open"]), float(x["close"])) or
            float(x["high"]) < float(x["low"])
            for x in confirmed
        )
        if bad_ohlc:
            errors.append(f"{tf}: invalid OHLC structure")
        gaps = sum(1 for a, b in zip(confirmed[:-1], confirmed[1:])
                   if int(b["ts"]) - int(a["ts"]) > expected * 1.5)
        if gaps:
            warnings.append(f"{tf}: {gaps} candle gaps in downloaded window")
    if not snapshot.get("ticker"):
        errors.append("ticker snapshot missing")
    if not snapshot.get("funding_rate"):
        warnings.append("funding-rate snapshot missing")
    if not snapshot.get("open_interest"):
        warnings.append("open-interest snapshot missing")
    return {"ok": not errors, "errors": errors, "warnings": warnings}
