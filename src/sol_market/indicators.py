"""Dependency-free technical indicators used by the SOL analysis engine."""
from __future__ import annotations
from math import sqrt
from typing import Iterable


def sma(values: Iterable[float], period: int) -> list[float | None]:
    data = list(values)
    if period < 1:
        raise ValueError("period must be >= 1")
    out: list[float | None] = [None] * len(data)
    for i in range(period - 1, len(data)):
        window = data[i - period + 1:i + 1]
        out[i] = sum(window) / period
    return out


def ema(values: Iterable[float], period: int) -> list[float | None]:
    data = list(values)
    if period < 1:
        raise ValueError("period must be >= 1")
    out: list[float | None] = [None] * len(data)
    if len(data) < period:
        return out
    seed = sum(data[:period]) / period
    out[period - 1] = seed
    alpha = 2.0 / (period + 1.0)
    current = seed
    for i in range(period, len(data)):
        current = alpha * data[i] + (1.0 - alpha) * current
        out[i] = current
    return out


def rsi(closes: Iterable[float], period: int = 14) -> list[float | None]:
    data = list(closes)
    out: list[float | None] = [None] * len(data)
    if period < 1:
        raise ValueError("period must be >= 1")
    if len(data) <= period:
        return out
    gains = [max(data[i] - data[i - 1], 0.0) for i in range(1, len(data))]
    losses = [max(data[i - 1] - data[i], 0.0) for i in range(1, len(data))]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    def value(g: float, l: float) -> float:
        if l == 0:
            return 100.0 if g > 0 else 50.0
        return 100.0 - 100.0 / (1.0 + g / l)
    out[period] = value(avg_gain, avg_loss)
    for i in range(period + 1, len(data)):
        j = i - 1
        avg_gain = (avg_gain * (period - 1) + gains[j]) / period
        avg_loss = (avg_loss * (period - 1) + losses[j]) / period
        out[i] = value(avg_gain, avg_loss)
    return out


def macd(closes: Iterable[float], fast: int = 12, slow: int = 26, signal: int = 9) -> dict[str, list[float | None]]:
    data = list(closes)
    ef, es = ema(data, fast), ema(data, slow)
    line = [None if a is None or b is None else a - b for a, b in zip(ef, es)]
    valid = [x for x in line if x is not None]
    sig_valid = ema(valid, signal)
    sig: list[float | None] = [None] * len(data)
    k = 0
    for i, x in enumerate(line):
        if x is not None:
            sig[i] = sig_valid[k]
            k += 1
    hist = [None if a is None or b is None else a - b for a, b in zip(line, sig)]
    return {"macd": line, "signal": sig, "histogram": hist}


def atr(highs: Iterable[float], lows: Iterable[float], closes: Iterable[float], period: int = 14) -> list[float | None]:
    h, l, c = list(highs), list(lows), list(closes)
    if not (len(h) == len(l) == len(c)):
        raise ValueError("high, low and close arrays must have equal lengths")
    tr: list[float] = []
    for i in range(len(c)):
        tr.append(h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i-1]), abs(l[i] - c[i-1])))
    return ema(tr, period)


def bollinger(closes: Iterable[float], period: int = 20, deviations: float = 2.0) -> dict[str, list[float | None]]:
    data = list(closes)
    mid = sma(data, period)
    upper: list[float | None] = [None] * len(data)
    lower: list[float | None] = [None] * len(data)
    for i in range(period - 1, len(data)):
        w = data[i-period+1:i+1]
        mean = sum(w) / period
        sd = sqrt(sum((x-mean)**2 for x in w) / period)
        upper[i], lower[i] = mean + deviations * sd, mean - deviations * sd
    return {"middle": mid, "upper": upper, "lower": lower}
