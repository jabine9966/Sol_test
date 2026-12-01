"""Indicator summary calculations; detailed reusable series are in indicator_engine."""
from __future__ import annotations
import math
from typing import Any
from .indicator_engine import build_indicator_snapshot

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
    """Wilder RSI smoothing."""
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

def timeframe_summary(candles: list[dict[str, Any]], precomputed: dict[str, Any] | None = None) -> dict[str, Any]:
    closed = [c for c in candles if c.get("confirmed")]
    if not closed:
        return {"status": "insufficient_data", "trend": "insufficient_data"}
    closes = [float(c["close"]) for c in closed]
    latest = closed[-1]
    snapshot = precomputed or build_indicator_snapshot(closed)
    series = snapshot["series"]
    latest_values = snapshot["latest"]
    ma20, ma60, ma120 = latest_values.get("ma20"), latest_values.get("ma60"), latest_values.get("ma120")
    rsi_value = latest_values.get("rsi14")
    macd_hist = latest_values.get("macd_hist")
    upper, mid, lower = latest_values.get("bb_upper"), latest_values.get("bb_middle"), latest_values.get("bb_lower")
    trend = "neutral"
    if ma20 is not None and ma60 is not None:
        if latest["close"] > ma20 > ma60 and (ma120 is None or ma60 > ma120):
            trend = "bullish"
        elif latest["close"] < ma20 < ma60 and (ma120 is None or ma60 < ma120):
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
    ema9, ema21, ema55 = latest_values.get("ema9"), latest_values.get("ema21"), latest_values.get("ema55")
    ema_state = "unavailable"
    if ema9 is not None and ema21 is not None and ema55 is not None:
        if ema9 > ema21 > ema55: ema_state = "bullish"
        elif ema9 < ema21 < ema55: ema_state = "bearish"
        else: ema_state = "mixed"
    st_dir = latest_values.get("supertrend_direction")
    supertrend_state = "unavailable" if st_dir is None else ("bullish" if st_dir == 1 else "bearish")
    plus_di, minus_di, adx = latest_values.get("dmi_plus"), latest_values.get("dmi_minus"), latest_values.get("adx14")
    dmi_state = "unavailable"
    if plus_di is not None and minus_di is not None:
        dmi_state = "bullish" if plus_di > minus_di else ("bearish" if plus_di < minus_di else "neutral")
        if adx is not None and adx >= 25:
            dmi_state += "_strong"
    return {
        "status": "ok", "timestamp": latest["ts"], "close": latest["close"],
        "change_pct": ((latest["close"] / closed[-2]["close"] - 1) * 100) if len(closed) > 1 else None,
        "trend": trend, "ema_state": ema_state, "rsi_state": rsi_state,
        "macd_state": macd_state, "supertrend_state": supertrend_state, "dmi_state": dmi_state,
        "bb_position": bb_position, "ma20": ma20, "ma60": ma60, "ma120": ma120,
        "rsi": rsi_value, "macd_hist": macd_hist, "bb_upper": upper, "bb_mid": mid, "bb_lower": lower,
    }
