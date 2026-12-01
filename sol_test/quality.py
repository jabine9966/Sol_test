"""Snapshot quality checks before indicators, signal monitoring, or strategy processing."""
from __future__ import annotations
import time
from typing import Any
from .config import TIMEFRAMES

TF_MS = {"5m": 300_000, "15m": 900_000, "30m": 1_800_000, "1H": 3_600_000, "2H": 7_200_000}

def _age_ms(timestamp: Any, now_ms: int) -> int | None:
    try:
        return now_ms - int(timestamp) if timestamp else None
    except (TypeError, ValueError):
        return None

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
        age_ms = now_ms - (int(latest["ts"]) + expected)
        max_age = max(expected * 2, 10 * 60_000)
        if age_ms > max_age:
            errors.append(f"{tf}: latest closed candle too stale ({age_ms//60000} min)")
        if len({int(x["ts"]) for x in confirmed}) != len(confirmed):
            errors.append(f"{tf}: duplicate candle timestamps")
        if any(float(x["high"]) < max(float(x["open"]), float(x["close"])) or
               float(x["low"]) > min(float(x["open"]), float(x["close"])) or
               float(x["high"]) < float(x["low"]) for x in confirmed):
            errors.append(f"{tf}: invalid OHLC structure")
        gaps = sum(1 for a, b in zip(confirmed[:-1], confirmed[1:])
                   if int(b["ts"]) - int(a["ts"]) > expected * 1.5)
        if gaps:
            warnings.append(f"{tf}: {gaps} candle gaps in downloaded window")
    ticker = snapshot.get("ticker", [])
    if not ticker:
        errors.append("ticker snapshot missing")
    else:
        ticker_age = _age_ms(ticker[0].get("ts"), now_ms)
        if ticker_age is not None and ticker_age > 90_000:
            errors.append(f"ticker snapshot stale ({ticker_age//1000}s)")
    funding = snapshot.get("funding_rate", [])
    if not funding:
        warnings.append("funding-rate snapshot missing")
    else:
        funding_age = _age_ms(funding[0].get("ts"), now_ms)
        if funding_age is not None and funding_age > 10 * 60_000:
            warnings.append(f"funding-rate snapshot stale ({funding_age//60000} min)")
    oi = snapshot.get("open_interest", [])
    if not oi:
        warnings.append("open-interest snapshot missing")
    else:
        oi_age = _age_ms(oi[0].get("ts"), now_ms)
        if oi_age is not None and oi_age > 10 * 60_000:
            warnings.append(f"open-interest snapshot stale ({oi_age//60000} min)")
    return {"ok": not errors, "errors": errors, "warnings": warnings}
