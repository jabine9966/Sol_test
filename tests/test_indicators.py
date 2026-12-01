import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
import numpy as np
import pandas as pd
import sol_engine
from sol_engine import indicators,summarize,normalize_symbol

def fake_data(n=300):
    times=pd.date_range("2025-01-01",periods=n,freq="15min",tz="UTC")
    close=100+np.linspace(0,15,n)+np.sin(np.arange(n)/8)
    return pd.DataFrame({"open_time":times,"close_time":times+pd.Timedelta(minutes=14),"open":close-.1,"high":close+.5,"low":close-.5,"close":close,"volume":1000,"quote_volume":100000,"taker_buy_base":600,"taker_buy_quote":60000})

def test_indicator_columns_and_ranges():
    data=indicators(fake_data())
    expected=["tenkan","kijun","span_a","span_b","ma20","ma60","ma120","bb_mid","bb_upper","bb_lower","ema9","ema21","ema55","supertrend","rsi14","plus_di","minus_di","adx","macd","macd_signal","macd_hist"]
    bands=data[["bb_upper","bb_mid","bb_lower"]].dropna()\n    assert (bands.bb_upper>=bands.bb_mid).all() and (bands.bb_mid>=bands.bb_lower).all()
    assert all(c in data.columns for c in expected)
    assert data.rsi14.dropna().between(0,100).all()
    assert data.ma120.notna().any()

def test_summary_fields():
    result=summarize(fake_data())
    assert result["bias"] in ("偏多","偏空","震荡/分歧")
    assert result["bull_score"]+result["bear_score"]==8
    assert result["close"]>0

def test_symbol_normalization():
    assert normalize_symbol("SOLUSDT")=="SOL-USDT-SWAP"
    assert normalize_symbol("sol-usdt")=="SOL-USDT-SWAP"

def test_okx_candle_conversion_and_confirm_filter(monkeypatch):
    now=pd.Timestamp.now(tz="UTC")
    old_ts=int((now-pd.Timedelta(hours=2)).timestamp()*1000)
    incomplete_ts=int((now-pd.Timedelta(minutes=5)).timestamp()*1000)
    rows=[[str(old_ts),"100","102","99","101","10","1000","1000","1"],
          [str(incomplete_ts),"101","103","100","102","11","1100","1100","0"]]
    monkeypatch.setattr(sol_engine,"api_get",lambda *a,**k:rows)
    df=sol_engine.fetch_klines("SOLUSDT","15m",300)
    assert len(df)==1
    assert df.close.iloc[0]==101
    assert pd.isna(df.taker_buy_base.iloc[0])

def test_okx_derivatives_failures_are_reported(monkeypatch):
    def fail(*args,**kwargs): raise sol_engine.DataError("mock endpoint down")
    monkeypatch.setattr(sol_engine,"api_get",fail)
    result=sol_engine.fetch_derivatives("SOLUSDT")
    assert len(result)==6
    assert all("error" in val for val in result.values())


def test_okx_derivatives_endpoint_paths_and_required_params(monkeypatch):
    captured=[]
    def mock_api(path,params,attempts=2):
        captured.append((path,params,attempts))
        return [{"mock":"data"}]
    monkeypatch.setattr(sol_engine,"api_get",mock_api)
    result=sol_engine.fetch_derivatives("SOLUSDT")
    assert len(result)==6
    expected={
        "funding":("/api/v5/public/funding-rate",{"instId":"SOL-USDT-SWAP"}),
        "open_interest":("/api/v5/public/open-interest",{"instId":"SOL-USDT-SWAP","instType":"SWAP"}),
        "taker_volume":("/api/v5/rubik/stat/taker-volume",{"ccy":"SOL","instType":"CONTRACTS","period":"5m"}),
        "global_long_short":("/api/v5/rubik/stat/contracts/long-short-account-ratio",{"ccy":"SOL","period":"5m"}),
        "top_trader_position_ratio":("/api/v5/rubik/stat/contracts/long-short-position-ratio-contract-top-trader",{"instId":"SOL-USDT-SWAP","period":"5m"}),
        "oi_history":("/api/v5/rubik/stat/contracts/open-interest-volume",{"ccy":"SOL","instType":"SWAP","period":"5m"}),
    }
    for key,(path,params) in expected.items():
        assert result[key]==[{"mock":"data"}]
        assert (path,params,2) in captured


def test_signal_helpers_and_stats(tmp_path):
    from signals import vote,stats,read,write
    p={"global_long_short":[["t","1.5"]],"top_trader_position_ratio":[["t","1.2"]],"taker_volume":[["t","20","30"]]}
    assert vote(p)==("long",3,3)
    records=[{"outcome":"WIN","result_r":1.5},{"outcome":"LOSS","result_r":-1},{"outcome":"EXPIRED","result_r":0},{"outcome":"OPEN","result_r":""}]
    s=stats(records)
    assert s["win_rate"]==50 and s["resolved"]==2 and s["expired"]==1 and s["open"]==1 and s["net_r"]==0.5
    f=tmp_path/"signals.csv";write(records,f);assert len(read(f))==4
