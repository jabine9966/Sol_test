"""RSI(14) trend-following strategy, long and short evaluated independently."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Any
from sol_market.indicators import rsi

ENTRY_VALIDITY = timedelta(hours=1)
OUTCOME_VALIDITY = timedelta(hours=4)
TAKE_PROFIT_PCT = 0.012
STOP_LOSS_PCT = 0.025


def detect_rsi_signals(candles: list[dict[str, Any]], timeframe: str) -> list[dict[str, Any]]:
    """Detect threshold crossovers on closed candles only.

    Candle keys: open_time, close_time, high, low, close. Times must be
    ISO-8601 strings or timezone-aware datetime objects.
    """
    if len(candles) < 16:
        return []
    ordered = sorted(candles, key=lambda x: _dt(x["close_time"]))
    values = rsi([float(x["close"]) for x in ordered], 14)
    i = len(ordered) - 1
    previous, current = values[i - 1], values[i]
    if previous is None or current is None:
        return []
    candle = ordered[i]
    midpoint = (float(candle["high"]) + float(candle["low"])) / 2.0
    triggered_at = _dt(candle["close_time"])
    rules = [
        ("LONG", 50.0, previous <= 50.0 < current),
        ("LONG", 70.0, previous <= 70.0 < current),
        ("SHORT", 50.0, previous >= 50.0 > current),
        ("SHORT", 30.0, previous >= 30.0 > current),
    ]
    signals = []
    for side, threshold, crossed in rules:
        if not crossed:
            continue
        if side == "LONG":
            tp = midpoint * (1.0 + TAKE_PROFIT_PCT)
            sl = midpoint * (1.0 - STOP_LOSS_PCT)
        else:
            tp = midpoint * (1.0 - TAKE_PROFIT_PCT)
            sl = midpoint * (1.0 + STOP_LOSS_PCT)
        signals.append({
            "strategy": "rsi_trend_14",
            "timeframe": timeframe,
            "direction": side,
            "rsi_threshold": threshold,
            "rsi_previous": round(float(previous), 4),
            "rsi_current": round(float(current), 4),
            "triggered_at": triggered_at.isoformat(),
            "entry_reference": midpoint,
            "take_profit": tp,
            "stop_loss": sl,
            "entry_expires_at": (triggered_at + ENTRY_VALIDITY).isoformat(),
            "outcome_expires_at": (triggered_at + ENTRY_VALIDITY + OUTCOME_VALIDITY).isoformat(),
            "signal_key": f"rsi_trend_14:{timeframe}:{side}:{int(threshold)}:{triggered_at.isoformat()}",
        })
    return signals


def _dt(value: str | datetime) -> datetime:
    parsed = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("candle timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)
