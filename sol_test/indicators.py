"""Indicator calculations used by the market summary and future strategy plugins."""
from __future__ import annotations
import math
from typing import Any


def sma(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def ema_series(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    alpha = 2.0 / (period + 1.0)
    out = [values[0]]
    for value in values[1:]:
        out.append(alpha * value + (1.0 - alpha) * out[-1])
    return out


def rsi(values: list[float], period: int = 14) -> float | None:
    """Wilder RSI smoothing (not simple rolling-average RSI)."""
    if len(values) < period + 1:
        return None
    deltas = [b - a for a, b in zip(values[:-1], values[1:])]
    seed = deltas[:period]
    avg_gain = sum(max(d, 0.0) for d in seed) / period
    avg_loss = sum(max(-d, 0.0) for d in seed) / period
    for diff in deltas[period:]:
        avg_gain = (avg_gain * (period - 1) + max(diff, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-diff, 0.0)) / period
    if avg_loss == 0:
        return 100.0 if avg_gain else 50.0
    return 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))


def macd(values: list[float]) -> tuple[float | None, float | None, float | None]:
    if len(values) < 35:
        return None, None, None
    fast, slow = ema_series(values, 12), ema_series(values, 26)
    line = [a - b for a, b in zip(fast, slow)]
    signal = ema_series(line, 9)
    return line[-1], signal[-1], line[-1] - signal[-1]


def bollinger(values: list[float], period: int = 20, width: float = 2.0) -> tuple[float | None, float | None, float | None]:
    if len(values) < period:
        return None, None, None
    sample = values[-period:]
    mean = sum(sample) / period
    variance = sum((x - mean) ** 2 for x in sample) / period
    sd = math.sqrt(variance)
    return mean + width * sd, mean, mean - width * sd


def timeframe_summary(candles: list[dict[str, Any]]) -> dict[str, Any]:
    closed = [c for c in candles if c.get("confirmed")]
    if not closed:
        return {"status": "insufficient_data", "trend": "insufficient_data"}
    closes = [float(c["close"]) for c in closed]
    latest = closed[-1]
    ma20, ma60 = sma(closes, 20), sma(closes, 60)
    rsi_value = rsi(closes)
    macd_line, macd_signal, macd_hist = macd(closes)
    upper, mid, lower = bollinger(closes)
    trend = "neutral"
    if ma20 is not None and ma60 is not None:
        if latest["close"] > ma20 > ma60:
            trend = "bullish"
        elif latest["close"] < ma20 < ma60:
            trend = "bearish"
    rsi_state = "unavailable"
    if rsi_value is not None:
        if rsi_value >= 70: rsi_state = "overbought"
        elif rsi_value <= 30: rsi_state = "oversold"
        elif rsi_value >= 55: rsi_state = "positive"
        elif rsi_value <= 45: rsi_state = "negative"
        else: rsi_state = "neutral"
    macd_state = "unavailable"
    if macd_hist is not None:
        macd_state = "positive" if macd_hist > 0 else ("negative" if macd_hist < 0 else "neutral")
    bb_position = "unavailable"
    if upper is not None and mid is not None and lower is not None:
        if latest["close"] > upper: bb_position = "above_upper"
        elif latest["close"] < lower: bb_position = "below_lower"
        elif latest["close"] >= mid: bb_position = "upper_half"
        else: bb_position = "lower_half"
    return {
        "status": "ok", "timestamp": latest["ts"], "close": latest["close"],
        "change_pct": ((latest["close"] / closed[-2]["close"] - 1) * 100) if len(closed) > 1 else None,
        "trend": trend, "rsi_state": rsi_state, "macd_state": macd_state, "bb_position": bb_position,
        "ma20": ma20, "ma60": ma60, "rsi": rsi_value,
        "macd_hist": macd_hist, "bb_upper": upper, "bb_mid": mid, "bb_lower": lower,
    }
