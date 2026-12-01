"""Shared indicator-series engine for strategy plugins and monitoring.

Indicator values are internal research inputs; README intentionally renders
qualitative states rather than parameter/value tables.
"""
from __future__ import annotations
import math
from typing import Any

def sma_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0:
        return out
    rolling = 0.0
    for i, value in enumerate(values):
        rolling += value
        if i >= period:
            rolling -= values[i - period]
        if i >= period - 1:
            out[i] = rolling / period
    return out

def ema_series(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if not values or period <= 0:
        return out
    alpha = 2.0 / (period + 1.0)
    out[0] = values[0]
    for i in range(1, len(values)):
        out[i] = alpha * values[i] + (1.0 - alpha) * float(out[i - 1])
    return out

def _wilder(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period or period <= 0:
        return out
    avg = sum(values[:period]) / period
    out[period - 1] = avg
    for i in range(period, len(values)):
        avg = (avg * (period - 1) + values[i]) / period
        out[i] = avg
    return out

def rsi_series(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    def value(g: float, l: float) -> float:
        if l == 0:
            return 100.0 if g else 50.0
        return 100.0 - 100.0 / (1.0 + g / l)
    out[period] = value(avg_gain, avg_loss)
    for i in range(period + 1, len(closes)):
        delta_index = i - 1
        avg_gain = (avg_gain * (period - 1) + gains[delta_index]) / period
        avg_loss = (avg_loss * (period - 1) + losses[delta_index]) / period
        out[i] = value(avg_gain, avg_loss)
    return out

def macd_series(closes: list[float], fast: int = 12, slow: int = 26, signal_period: int = 9) -> dict[str, list[float | None]]:
    fast_ema, slow_ema = ema_series(closes, fast), ema_series(closes, slow)
    line: list[float | None] = [None if a is None or b is None else a - b for a, b in zip(fast_ema, slow_ema)]
    numeric_line = [float(x) for x in line if x is not None]
    signal_raw = ema_series(numeric_line, signal_period)
    signal: list[float | None] = [None] * len(closes)
    start = len(closes) - len(signal_raw)
    for j, value in enumerate(signal_raw):
        signal[start + j] = value
    hist = [None if a is None or b is None else a - b for a, b in zip(line, signal)]
    return {"line": line, "signal": signal, "hist": hist}

def bollinger_series(closes: list[float], period: int = 20, width: float = 2.0) -> dict[str, list[float | None]]:
    upper: list[float | None] = [None] * len(closes)
    middle = sma_series(closes, period)
    lower: list[float | None] = [None] * len(closes)
    for i in range(period - 1, len(closes)):
        sample = closes[i - period + 1:i + 1]
        mean = float(middle[i])
        sd = math.sqrt(sum((x - mean) ** 2 for x in sample) / period)
        upper[i], lower[i] = mean + width * sd, mean - width * sd
    return {"upper": upper, "middle": middle, "lower": lower}

def atr_series(candles: list[dict[str, Any]], period: int = 10) -> list[float | None]:
    trs: list[float] = []
    for i, candle in enumerate(candles):
        high, low = float(candle["high"]), float(candle["low"])
        if i == 0:
            trs.append(high - low)
        else:
            prev_close = float(candles[i - 1]["close"])
            trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    return _wilder(trs, period)

def dmi_series(candles: list[dict[str, Any]], period: int = 14) -> dict[str, list[float | None]]:
    n = len(candles)
    plus_dm, minus_dm, tr = [0.0] * n, [0.0] * n, [0.0] * n
    for i, c in enumerate(candles):
        high, low = float(c["high"]), float(c["low"])
        if i == 0:
            tr[i] = high - low
            continue
        prev_high, prev_low, prev_close = float(candles[i-1]["high"]), float(candles[i-1]["low"]), float(candles[i-1]["close"])
        up, down = high - prev_high, prev_low - low
        plus_dm[i] = up if up > down and up > 0 else 0.0
        minus_dm[i] = down if down > up and down > 0 else 0.0
        tr[i] = max(high - low, abs(high - prev_close), abs(low - prev_close))
    sm_tr, sm_plus, sm_minus = _wilder(tr, period), _wilder(plus_dm, period), _wilder(minus_dm, period)
    plus_di: list[float | None] = [None] * n
    minus_di: list[float | None] = [None] * n
    dx: list[float | None] = [None] * n
    for i in range(n):
        if sm_tr[i] is None or sm_tr[i] == 0 or sm_plus[i] is None or sm_minus[i] is None:
            continue
        plus_di[i] = 100.0 * sm_plus[i] / sm_tr[i]
        minus_di[i] = 100.0 * sm_minus[i] / sm_tr[i]
        denom = float(plus_di[i]) + float(minus_di[i])
        dx[i] = 100.0 * abs(float(plus_di[i]) - float(minus_di[i])) / denom if denom else 0.0
    adx: list[float | None] = [None] * n
    valid_dx = [(i, float(x)) for i, x in enumerate(dx) if x is not None]
    if len(valid_dx) >= period:
        seed_items = valid_dx[:period]
        seed_index = seed_items[-1][0]
        current = sum(x for _, x in seed_items) / period
        adx[seed_index] = current
        for i, x in valid_dx[period:]:
            current = (current * (period - 1) + x) / period
            adx[i] = current
    return {"plus_di": plus_di, "minus_di": minus_di, "adx": adx}

def supertrend_series(candles: list[dict[str, Any]], period: int = 10, multiplier: float = 3.0) -> dict[str, list[Any]]:
    n = len(candles)
    atr = atr_series(candles, period)
    upper: list[float | None] = [None] * n
    lower: list[float | None] = [None] * n
    trend: list[int | None] = [None] * n
    value: list[float | None] = [None] * n
    for i, c in enumerate(candles):
        if atr[i] is None:
            continue
        mid = (float(c["high"]) + float(c["low"])) / 2.0
        basic_upper, basic_lower = mid + multiplier * float(atr[i]), mid - multiplier * float(atr[i])
        if i == 0 or upper[i - 1] is None or lower[i - 1] is None:
            upper[i], lower[i], trend[i] = basic_upper, basic_lower, 1
        else:
            prev_close = float(candles[i - 1]["close"])
            upper[i] = basic_upper if basic_upper < float(upper[i-1]) or prev_close > float(upper[i-1]) else upper[i-1]
            lower[i] = basic_lower if basic_lower > float(lower[i-1]) or prev_close < float(lower[i-1]) else lower[i-1]
            prev_trend = trend[i - 1] if trend[i - 1] is not None else 1
            close = float(c["close"])
            if close > float(upper[i-1]):
                trend[i] = 1
            elif close < float(lower[i-1]):
                trend[i] = -1
            else:
                trend[i] = prev_trend
        value[i] = lower[i] if trend[i] == 1 else upper[i]
    return {"value": value, "direction": trend, "upper": upper, "lower": lower, "atr": atr}

def build_indicator_snapshot(candles: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute reusable indicator series once from confirmed candles."""
    closed = [c for c in candles if c.get("confirmed")]
    closes = [float(c["close"]) for c in closed]
    macd = macd_series(closes)
    bb = bollinger_series(closes)
    dmi = dmi_series(closed)
    st = supertrend_series(closed)
    indicators: dict[str, Any] = {
        "ma20": sma_series(closes, 20), "ma30": sma_series(closes, 30), "ma60": sma_series(closes, 60), "ma120": sma_series(closes, 120),
        "ema9": ema_series(closes, 9), "ema10": ema_series(closes, 10), "ema21": ema_series(closes, 21), "ema55": ema_series(closes, 55),
        "rsi14": rsi_series(closes, 14),
        "macd_line": macd["line"], "macd_signal": macd["signal"], "macd_hist": macd["hist"],
        "bb_upper": bb["upper"], "bb_middle": bb["middle"], "bb_lower": bb["lower"],
        "atr10": st["atr"], "supertrend": st["value"], "supertrend_direction": st["direction"],
        "dmi_plus": dmi["plus_di"], "dmi_minus": dmi["minus_di"], "adx14": dmi["adx"],
    }
    latest = {name: series[-1] if series else None for name, series in indicators.items()}
    return {"timestamps": [int(c["ts"]) for c in closed], "candles": closed,
            "series": indicators, "latest": latest}
