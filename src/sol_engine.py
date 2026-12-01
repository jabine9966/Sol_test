"""OKX public market-data and indicator engine; research only, no trading functionality."""
from __future__ import annotations
import time
from typing import Any
import requests
import pandas as pd
import numpy as np

BASES = ["https://www.okx.com", "https://okx.com"]
TIMEFRAMES = ["4h", "2h", "1h", "30m", "15m"]
OKX_BARS = {"4h":"4H", "2h":"2H", "1h":"1H", "30m":"30m", "15m":"15m"}
INTERVAL_MINUTES = {"4h":240,"2h":120,"1h":60,"30m":30,"15m":15}
OKX_INST_ID = "SOL-USDT-SWAP"

class DataError(RuntimeError):
    pass

def api_get(path: str, params: dict[str, Any] | None = None, attempts: int = 2):
    errors=[]
    for base in BASES:
        for attempt in range(attempts):
            try:
                response=requests.get(base+path,params=params,timeout=(5,12),headers={"User-Agent":"SOL-OKX-analysis/1.0"})
                if response.status_code >= 400:
                    errors.append(f"{base}: HTTP {response.status_code} {response.text[:240]}")
                    if response.status_code in (403,404,451) or attempt==attempts-1: break
                    time.sleep(.6); continue
                payload=response.json()
                if not isinstance(payload,dict) or payload.get("code")!="0":
                    errors.append(f"{base}: OKX API response {payload}")
                    break
                return payload.get("data",[])
            except (requests.RequestException,ValueError) as exc:
                errors.append(f"{base}: {type(exc).__name__}: {exc}")
                if attempt < attempts-1: time.sleep(.6)
    raise DataError(f"{path} failed across OKX host attempts: "+" || ".join(errors))

def normalize_symbol(symbol="SOLUSDT"):
    s=symbol.upper().replace("-","")
    if s.endswith("USDT"):
        return s[:-4]+"-USDT-SWAP"
    if s.endswith("USD"):
        return s[:-3]+"-USD-SWAP"
    raise ValueError(f"Unsupported symbol format {symbol}; expected e.g. SOLUSDT")

def fetch_klines(symbol="SOLUSDT", interval="15m", limit=300):
    inst_id=normalize_symbol(symbol)
    bar=OKX_BARS.get(interval)
    if not bar: raise ValueError(f"Unsupported timeframe: {interval}")
    limit=max(1,min(int(limit),300))
    raw=api_get("/api/v5/market/candles",{"instId":inst_id,"bar":bar,"limit":str(limit)})
    if not raw or len(raw[0])<9: raise DataError(f"Malformed OKX candle response ({interval})")
    names=["open_time","open","high","low","close","volume","vol_ccy","quote_volume","confirm"]
    df=pd.DataFrame(raw,columns=names)
    for col in ["open","high","low","close","volume","vol_ccy","quote_volume"]:
        df[col]=pd.to_numeric(df[col],errors="coerce")
    df["open_time"]=pd.to_datetime(pd.to_numeric(df.open_time),unit="ms",utc=True)
    df["close_time"]=df.open_time+pd.to_timedelta(INTERVAL_MINUTES[interval],unit="m")-pd.Timedelta(milliseconds=1)
    df=df.dropna(subset=["open","high","low","close"]).sort_values("open_time").drop_duplicates("open_time")
    # OKX confirm=1 is the authoritative closed-candle flag.
    df=df[df.confirm.astype(str)=="1"]
    df=df[df.close_time < pd.Timestamp.now(tz="UTC")].reset_index(drop=True)
    # OKX public candles don't expose Binance's taker-buy fields.
    df["taker_buy_base"]=np.nan
    df["taker_buy_quote"]=np.nan
    return df

def fetch_derivatives(symbol="SOLUSDT"):
    """Fetch six public OKX derivatives statistics endpoints; each is isolated so partial results survive."""
    inst_id=normalize_symbol(symbol)
    ccy=inst_id.split("-")[0]
    endpoint_params={
        "funding":("/api/v5/public/funding-rate",{"instId":inst_id}),
        "open_interest":("/api/v5/public/open-interest",{"instId":inst_id,"instType":"SWAP"}),
        "taker_volume":("/api/v5/rubik/stat/taker-volume",{"ccy":ccy,"instType":"CONTRACTS","period":"5m"}),
        "global_long_short":("/api/v5/rubik/stat/contracts/long-short-account-ratio",{"ccy":ccy,"period":"5m"}),
        "top_trader_position_ratio":("/api/v5/rubik/stat/contracts/long-short-position-ratio-contract-top-trader",{"instId":inst_id,"period":"5m"}),
        "oi_history":("/api/v5/rubik/stat/contracts/open-interest-volume",{"ccy":ccy,"instType":"SWAP","period":"5m"}),
    }
    out={}
    for key,(path,params) in endpoint_params.items():
        try:
            data=api_get(path,params,attempts=2)
            out[key]=data if data is not None else []
        except Exception as exc:
            out[key]={"error":str(exc)}
    return out


def indicators(df):
    d=df.copy()
    h,l,c=d.high,d.low,d.close
    d["tenkan"]=(h.rolling(9).max()+l.rolling(9).min())/2
    d["kijun"]=(h.rolling(26).max()+l.rolling(26).min())/2
    d["span_a"]=(d.tenkan+d.kijun)/2
    d["span_b"]=(h.rolling(52).max()+l.rolling(52).min())/2
    for n in (20,60,120): d[f"ma{n}"]=c.rolling(n).mean()\n    d["bb_mid"]=c.rolling(20).mean()\n    d["bb_std"]=c.rolling(20).std(ddof=0)\n    d["bb_upper"]=d.bb_mid+2*d.bb_std\n    d["bb_lower"]=d.bb_mid-2*d.bb_std
    for n in (9,21,55): d[f"ema{n}"]=c.ewm(span=n,adjust=False).mean()
    tr=pd.concat([h-l,(h-c.shift()).abs(),(l-c.shift()).abs()],axis=1).max(axis=1)
    atr10=tr.ewm(alpha=1/10,adjust=False,min_periods=10).mean()
    d["atr10"]=atr10
    midpoint=(h+l)/2
    basic_upper,basic_lower=midpoint+3*atr10,midpoint-3*atr10
    upper,lower=basic_upper.copy(),basic_lower.copy()
    st=pd.Series(np.nan,index=d.index)
    direction=pd.Series(0,index=d.index,dtype=int)
    for i in range(len(d)):
        if pd.isna(atr10.iloc[i]): continue
        if i and pd.notna(upper.iloc[i-1]) and pd.notna(lower.iloc[i-1]):
            upper.iloc[i]=basic_upper.iloc[i] if (basic_upper.iloc[i]<upper.iloc[i-1] or c.iloc[i-1]>upper.iloc[i-1]) else upper.iloc[i-1]
            lower.iloc[i]=basic_lower.iloc[i] if (basic_lower.iloc[i]>lower.iloc[i-1] or c.iloc[i-1]<lower.iloc[i-1]) else lower.iloc[i-1]
        prior_dir=direction.iloc[i-1] if i else 1
        direction.iloc[i]=prior_dir
        if c.iloc[i]>upper.iloc[i]: direction.iloc[i]=1
        elif c.iloc[i]<lower.iloc[i]: direction.iloc[i]=-1
        st.iloc[i]=lower.iloc[i] if direction.iloc[i]>=0 else upper.iloc[i]
    d["supertrend"],d["supertrend_dir"]=st,direction
    delta=c.diff()
    avg_gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    avg_loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    d["rsi14"]=100-100/(1+avg_gain/avg_loss.replace(0,np.nan))
    plus_move,minus_move=h.diff(),-l.diff()
    plus_dm=plus_move.where((plus_move>minus_move)&(plus_move>0),0.0)
    minus_dm=minus_move.where((minus_move>plus_move)&(minus_move>0),0.0)
    sm_tr=tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    d["plus_di"]=100*plus_dm.ewm(alpha=1/14,adjust=False,min_periods=14).mean()/sm_tr
    d["minus_di"]=100*minus_dm.ewm(alpha=1/14,adjust=False,min_periods=14).mean()/sm_tr
    dx=100*(d.plus_di-d.minus_di).abs()/(d.plus_di+d.minus_di)
    d["adx"]=dx.ewm(alpha=1/14,adjust=False,min_periods=14).mean()
    d["macd"]=c.ewm(span=12,adjust=False).mean()-c.ewm(span=26,adjust=False).mean()
    d["macd_signal"]=d.macd.ewm(span=9,adjust=False).mean()
    d["macd_hist"]=d.macd-d.macd_signal
    return d

def summarize(df):
    d=indicators(df)
    if d.empty: raise DataError("No completed candles available")
    row=d.iloc[-1]
    fields=["close","tenkan","kijun","span_a","span_b","ma20","ma60","ma120","bb_mid","bb_upper","bb_lower","ema9","ema21","ema55","supertrend","supertrend_dir","rsi14","plus_di","minus_di","adx","macd","macd_signal","macd_hist"]
    summary={k:(None if pd.isna(row[k]) else float(row[k])) for k in fields}
    checks=[
        row.close>row.kijun if pd.notna(row.kijun) else False,
        row.tenkan>row.kijun if pd.notna(row.kijun) else False,
        row.ema9>row.ema21,row.ema21>row.ema55,
        row.close>row.ma20 if pd.notna(row.ma20) else False,
        row.supertrend_dir>0,
        row.plus_di>row.minus_di if pd.notna(row.minus_di) else False,
        row.macd>row.macd_signal,
    ]
    bulls=int(sum(checks))
    summary["bull_score"],summary["bear_score"]=bulls,8-bulls
    summary["bias"]="偏多" if bulls>=6 else "偏空" if bulls<=2 else "震荡/分歧"
    summary["closed_candle_time"]=row.close_time.isoformat()
    return summary
