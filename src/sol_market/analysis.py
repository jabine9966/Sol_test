"""Technical feature extraction for each configured candle timeframe."""
from __future__ import annotations
from sol_market.indicators import sma, ema, rsi, macd, atr, bollinger


def analyze_candles(candles: list[dict]) -> dict:
    if len(candles) < 35:
        raise ValueError("at least 35 closed candles are required for RSI/MACD analysis")
    ordered = sorted(candles, key=lambda x: x["close_time"])
    highs = [float(x["high"]) for x in ordered]
    lows = [float(x["low"]) for x in ordered]
    closes = [float(x["close"]) for x in ordered]
    m = macd(closes)
    bb = bollinger(closes, 20, 2.0)
    last = len(closes) - 1
    def latest(values):
        return None if values[last] is None else round(float(values[last]), 8)
    return {
        "close": round(closes[last], 2),
        "ma20": latest(sma(closes, 20)),
        "ma60": latest(sma(closes, 60)),
        "ema9": latest(ema(closes, 9)),
        "ema21": latest(ema(closes, 21)),
        "ema55": latest(ema(closes, 55)),
        "rsi14": latest(rsi(closes, 14)),
        "macd": latest(m["macd"]),
        "macd_signal": latest(m["signal"]),
        "macd_histogram": latest(m["histogram"]),
        "atr14": latest(atr(highs, lows, closes, 14)),
        "bollinger_upper": latest(bb["upper"]),
        "bollinger_middle": latest(bb["middle"]),
        "bollinger_lower": latest(bb["lower"]),
        "closed_candle_time": ordered[last]["close_time"],
        "closed_candle_count": len(ordered),
    }
