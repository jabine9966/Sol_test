import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"src"))
import numpy as np
import pandas as pd
from sol_engine import indicators, summarize

def fake_data(n=300):
    times = pd.date_range("2025-01-01", periods=n, freq="15min", tz="UTC")
    close = 100 + np.linspace(0, 15, n) + np.sin(np.arange(n)/8)
    return pd.DataFrame({"open_time":times, "close_time":times+pd.Timedelta(minutes=14),
        "open":close-.1,"high":close+.5,"low":close-.5,"close":close,
        "volume":1000,"quote_volume":100000,"taker_buy_base":600,"taker_buy_quote":60000})

def test_indicator_columns_and_ranges():
    data = indicators(fake_data())
    expected = ["tenkan","kijun","span_a","span_b","ma20","ma60","ma120",
        "ema9","ema21","ema55","supertrend","rsi14","plus_di","minus_di",
        "adx","macd","macd_signal","macd_hist"]
    assert all(c in data.columns for c in expected)
    assert data.rsi14.dropna().between(0,100).all()
    assert data.ma120.notna().any()

def test_summary_fields():
    result = summarize(fake_data())
    assert result["bias"] in ("偏多","偏空","震荡/分歧")
    assert result["bull_score"] + result["bear_score"] == 8
    assert result["close"] > 0
