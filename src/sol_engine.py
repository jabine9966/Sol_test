"""SOLUSDT public-market-data and indicator engine; no trading functionality."""
from __future__ import annotations
import time
from typing import Any
import requests
import pandas as pd
import numpy as np

BASES = ["https://fapi.binance.com", "https://fapi1.binance.com", "https://fapi2.binance.com", "https://fapi3.binance.com"]
TIMEFRAMES = ["4h", "2h", "1h", "30m", "15m"]

class DataError(RuntimeError):
    pass

def api_get(path: str, params: dict[str, Any] | None = None, attempts: int = 2):
    errors = []
    for base in BASES:
        for attempt in range(attempts):
            try:
                response = requests.get(base + path, params=params, timeout=(5, 10), headers={"User-Agent": "SOLUSDT-analysis/1.0"})
                if response.status_code >= 400:
                    detail = response.text[:300].replace("\n", " ")
                    errors.append(f"{base}: HTTP {response.status_code} {detail}")
                    if response.status_code in (403, 404, 451) or attempt == attempts - 1:
                        break
                    time.sleep(0.8)
                    continue
                payload = response.json()
                if isinstance(payload, dict) and payload.get("code", 0) < 0:
                    errors.append(f"{base}: Binance API error {payload}")
                    break
                return payload
            except (requests.RequestException, ValueError) as exc:
                errors.append(f"{base}: {type(exc).__name__}: {exc}")
                if attempt < attempts - 1:
                    time.sleep(0.8)
    raise DataError(f"{path} failed across Binance hosts: " + " || ".join(errors))

def fetch_klines(symbol="SOLUSDT", interval="15m", limit=500):
    raw = api_get("/fapi/v1/klines", {"symbol": symbol, "interval": interval, "limit": limit})
    if not raw or len(raw[0]) < 12:
        raise DataError(f"Malformed kline response ({interval})")
    names = ["open_time","open","high","low","close","volume","close_time","quote_volume","trades","taker_buy_base","taker_buy_quote","ignore"]
    df = pd.DataFrame(raw, columns=names)
    for col in ["open","high","low","close","volume","quote_volume","taker_buy_base","taker_buy_quote"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
    df["close_time"] = pd.to_datetime(df["close_time"], unit="ms", utc=True)
    df = df.dropna(subset=["open","high","low","close"]).sort_values("open_time").drop_duplicates("open_time")
    return df[df.close_time < pd.Timestamp.now(tz="UTC")].reset_index(drop=True)

def fetch_derivatives(symbol="SOLUSDT"):
    endpoints = {
        "funding": ("/fapi/v1/premiumIndex", {"symbol":symbol}),
        "open_interest": ("/fapi/v1/openInterest", {"symbol":symbol}),
        "taker_ratio": ("/futures/data/takerlongshortRatio", {"symbol":symbol,"period":"5m","limit":12}),
        "global_long_short": ("/futures/data/globalLongShortAccountRatio", {"symbol":symbol,"period":"5m","limit":12}),
        "top_trader_position_ratio": ("/futures/data/topLongShortPositionRatio", {"symbol":symbol,"period":"5m","limit":12}),
        "oi_history": ("/futures/data/openInterestHist", {"symbol":symbol,"period":"5m","limit":12}),
    }
    result = {}
    for key, (endpoint, params) in endpoints.items():
        try:
            result[key] = api_get(endpoint, params, attempts=1)
        except Exception as exc:
            result[key] = {"error": str(exc)}
    return result

def indicators(df):
    d = df.copy()
    h, l, c = d.high, d.low, d.close
    d["tenkan"] = (h.rolling(9).max() + l.rolling(9).min()) / 2
    d["kijun"] = (h.rolling(26).max() + l.rolling(26).min()) / 2
    d["span_a"] = (d.tenkan + d.kijun) / 2
    d["span_b"] = (h.rolling(52).max() + l.rolling(52).min()) / 2
    for n in (20, 60, 120):
        d[f"ma{n}"] = c.rolling(n).mean()
    for n in (9, 21, 55):
        d[f"ema{n}"] = c.ewm(span=n, adjust=False).mean()
    tr = pd.concat([h-l, (h-c.shift()).abs(), (l-c.shift()).abs()], axis=1).max(axis=1)
    atr10 = tr.ewm(alpha=1/10, adjust=False, min_periods=10).mean()
    d["atr10"] = atr10
    midpoint = (h+l)/2
    basic_upper, basic_lower = midpoint+3*atr10, midpoint-3*atr10
    upper, lower = basic_upper.copy(), basic_lower.copy()
    st = pd.Series(np.nan, index=d.index)
    direction = pd.Series(0, index=d.index, dtype=int)
    for i in range(len(d)):
        if pd.isna(atr10.iloc[i]):
            continue
        if i and pd.notna(upper.iloc[i-1]) and pd.notna(lower.iloc[i-1]):
            upper.iloc[i] = basic_upper.iloc[i] if (basic_upper.iloc[i] < upper.iloc[i-1] or c.iloc[i-1] > upper.iloc[i-1]) else upper.iloc[i-1]
            lower.iloc[i] = basic_lower.iloc[i] if (basic_lower.iloc[i] > lower.iloc[i-1] or c.iloc[i-1] < lower.iloc[i-1]) else lower.iloc[i-1]
        prior_dir = direction.iloc[i-1] if i else 1
        direction.iloc[i] = prior_dir
        if c.iloc[i] > upper.iloc[i]: direction.iloc[i] = 1
        elif c.iloc[i] < lower.iloc[i]: direction.iloc[i] = -1
        st.iloc[i] = lower.iloc[i] if direction.iloc[i] >= 0 else upper.iloc[i]
    d["supertrend"], d["supertrend_dir"] = st, direction
    delta = c.diff()
    avg_gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    avg_loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    d["rsi14"] = 100 - 100/(1 + avg_gain/avg_loss.replace(0, np.nan))
    plus_move, minus_move = h.diff(), -l.diff()
    plus_dm = plus_move.where((plus_move > minus_move) & (plus_move > 0), 0.0)
    minus_dm = minus_move.where((minus_move > plus_move) & (minus_move > 0), 0.0)
    sm_tr = tr.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    d["plus_di"] = 100*plus_dm.ewm(alpha=1/14, adjust=False, min_periods=14).mean()/sm_tr
    d["minus_di"] = 100*minus_dm.ewm(alpha=1/14, adjust=False, min_periods=14).mean()/sm_tr
    dx = 100*(d.plus_di-d.minus_di).abs()/(d.plus_di+d.minus_di)
    d["adx"] = dx.ewm(alpha=1/14, adjust=False, min_periods=14).mean()
    d["macd"] = c.ewm(span=12, adjust=False).mean()-c.ewm(span=26, adjust=False).mean()
    d["macd_signal"] = d.macd.ewm(span=9, adjust=False).mean()
    d["macd_hist"] = d.macd-d.macd_signal
    return d

def summarize(df):
    d = indicators(df)
    if d.empty: raise DataError("No completed candles available")
    row = d.iloc[-1]
    fields = ["close","tenkan","kijun","span_a","span_b","ma20","ma60","ma120","ema9","ema21","ema55","supertrend","supertrend_dir","rsi14","plus_di","minus_di","adx","macd","macd_signal","macd_hist"]
    summary = {k: (None if pd.isna(row[k]) else float(row[k])) for k in fields}
    checks = [
        row.close > row.kijun if pd.notna(row.kijun) else False,
        row.tenkan > row.kijun if pd.notna(row.kijun) else False,
        row.ema9 > row.ema21, row.ema21 > row.ema55,
        row.close > row.ma20 if pd.notna(row.ma20) else False,
        row.supertrend_dir > 0,
        row.plus_di > row.minus_di if pd.notna(row.minus_di) else False,
        row.macd > row.macd_signal,
    ]
    bulls = int(sum(checks))
    summary["bull_score"], summary["bear_score"] = bulls, 8-bulls
    summary["bias"] = "偏多" if bulls >= 6 else "偏空" if bulls <= 2 else "震荡/分歧"
    summary["closed_candle_time"] = row.close_time.isoformat()
    return summary
