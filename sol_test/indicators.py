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
    if len(values) < period + 1:
        return None
    gains, losses = [], []
    for a, b in zip(values[-period-1:-1], values[-period:]):
        diff = b - a
        gains.append(max(diff, 0.0)); losses.append(max(-diff, 0.0))
    avg_gain, avg_loss = sum(gains) / period, sum(losses) / period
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
    return {
        "status": "ok", "timestamp": latest["ts"], "close": latest["close"],
        "change_pct": ((latest["close"] / closed[-2]["close"] - 1) * 100) if len(closed) > 1 else None,
        "trend": trend, "ma20": ma20, "ma60": ma60, "rsi": rsi_value,
        "macd_hist": macd_hist, "bb_upper": upper, "bb_mid": mid, "bb_lower": lower,
    }
