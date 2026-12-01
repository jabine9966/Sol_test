"""Historical derivative-window calculations using exchange-provided series."""
from __future__ import annotations
from typing import Any

WINDOWS_MS = {"5m": 5*60_000, "15m": 15*60_000, "30m": 30*60_000, "1H": 60*60_000, "2H": 120*60_000}
TOLERANCE_MS = {"5m": 2*60_000, "15m": 4*60_000, "30m": 8*60_000, "1H": 15*60_000, "2H": 30*60_000}

def _ts(row: dict[str, Any]) -> int | None:
    for k in ("ts", "timestamp", "time"):
        try:
            if row.get(k) is not None:
                return int(row[k])
        except (TypeError, ValueError):
            pass
    return None

def _num(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        try:
            v=row.get(key)
            if v not in (None, ""):
                return float(v)
        except (TypeError, ValueError):
            continue
    return None

def _series(dataset: dict[str, Any], name: str) -> list[dict[str, Any]]:
    raw=dataset.get("data") if isinstance(dataset,dict) and dataset.get("status")=="ok" else []
    schemas={
        "taker_volume": ("ts","sellVol","buyVol"),
        "open_interest_history": ("ts","oi","oiCcy","oiUsd"),
        "long_short_accounts": ("ts","ratio"),
        "top_trader_accounts": ("ts","longShortAcctRatio"),
        "top_trader_positions": ("ts","longShortPosRatio"),
    }
    normalized=[]
    for r in raw or []:
        if isinstance(r,dict):
            normalized.append(r)
        elif isinstance(r,(list,tuple)) and name in schemas and len(r)>=len(schemas[name]):
            normalized.append(dict(zip(schemas[name],r)))
    return sorted((r for r in normalized if _ts(r) is not None), key=lambda r:_ts(r) or 0)

def _nearest(rows: list[dict[str, Any]], target: int, tol: int) -> dict[str, Any] | None:
    valid=[r for r in rows if abs((_ts(r) or 0)-target)<=tol]
    return min(valid,key=lambda r:abs((_ts(r) or 0)-target)) if valid else None

def _metric_change(rows: list[dict[str, Any]], key_options: tuple[str,...], target: int, tol: int, now: int) -> tuple[float|None,float|None]:
    current=_nearest(rows,now,5*60_000)
    previous=_nearest(rows,target,tol)
    a=_num(current or {},*key_options); b=_num(previous or {},*key_options)
    if a is None or b is None: return a,None
    pct=(a/b-1)*100 if b else None
    return a,pct

def build_derivative_windows(snapshot: dict[str, Any]) -> dict[str,dict[str,Any]]:
    rubik=snapshot.get("rubik",{})
    series={name:_series(ds,name) for name,ds in rubik.items()}
    candle5=snapshot.get("candles",{}).get("5m",[])
    closed=[c for c in candle5 if c.get("confirmed")]
    if not closed: return {tf:{"status":"insufficient_history"} for tf in WINDOWS_MS}
    latest=closed[-1]
    now=int(latest["ts"])+300_000
    windows={}
    for tf,duration in WINDOWS_MS.items():
        ref=_nearest([{"ts":c["ts"],"close":c["close"]} for c in closed[:-1]],now-duration,TOLERANCE_MS[tf])
        price_pct=(float(latest["close"])/float(ref["close"])-1)*100 if ref and float(ref["close"]) else None
        row={"status":"ok" if price_pct is not None else "partial","price_change_pct":price_pct}
        # OKX Rubik series are timestamped, allowing historical window comparisons without local sample alignment.
        oi,oi_pct=_metric_change(series.get("open_interest_history",[]),("oiUsd","oiUSDT","oi","openInterest"),now-duration,TOLERANCE_MS[tf],now)
        row["oi_usd_current"]=oi; row["oi_usd_change_pct"]=oi_pct
        taker_current=_nearest(series.get("taker_volume",[]),now,5*60_000)
        taker_ref=_nearest(series.get("taker_volume",[]),now-duration,TOLERANCE_MS[tf])
        buy=_num(taker_current or {},"buyVol","buyVolume","buy")
        sell=_num(taker_current or {},"sellVol","sellVolume","sell")
        row["taker_buy_volume"]=buy; row["taker_sell_volume"]=sell
        row["taker_net_volume"]=buy-sell if buy is not None and sell is not None else None
        b0=_num(taker_ref or {},"buyVol","buyVolume","buy"); s0=_num(taker_ref or {},"sellVol","sellVolume","sell")
        net0=b0-s0 if b0 is not None and s0 is not None else None
        row["taker_net_change_pct"]=(abs(row["taker_net_volume"])/abs(net0)-1)*100 if row["taker_net_volume"] is not None and net0 not in (None,0) else None
        for metric, dataset in (("long_short_accounts","long_short_accounts"),("top_trader_accounts","top_trader_accounts"),("top_trader_positions","top_trader_positions")):
            keys={"long_short_accounts":("ratio",),"top_trader_accounts":("longShortAcctRatio",),"top_trader_positions":("longShortPosRatio",)}[dataset]
            current,pct=_metric_change(series.get(dataset,[]),keys,now-duration,TOLERANCE_MS[tf],now)
            row[metric+"_ratio"]=current; row[metric+"_change_pct"]=pct
        windows[tf]=row
    return windows
