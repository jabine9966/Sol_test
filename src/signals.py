import csv
from pathlib import Path
import pandas as pd
from sol_engine import indicators
FILE=Path("data/trade_signals.csv")
FIELDS="signal_id,created_bjt,closed_candle_utc,direction,entry,stop_loss,take_profit_1,take_profit_2,risk_per_unit,confirm_rule,expiry_utc,status,outcome,exit_time_utc,exit_price,bars_held,result_r".split(",")
def vote(data):
    votes=[]
    for key in ("global_long_short","top_trader_position_ratio"):
        rows=data.get(key,[])
        if rows:
            try:
                v=float(rows[0][-1] if isinstance(rows[0],(list,tuple)) else rows[0].get("ratio",rows[0].get("longShortRatio",0)))
                votes.append("long" if v>1 else "short" if v<1 else None)
            except (TypeError,ValueError):pass
    rows=data.get("taker_volume",[])
    if rows:
        try:
            sell,buy=float(rows[0][1]),float(rows[0][2]);votes.append("long" if buy>sell else "short" if sell>buy else None)
        except (TypeError,ValueError,IndexError):pass
    votes=[x for x in votes if x]
    if not votes:return None,0,0
    a,b=votes.count("long"),votes.count("short")
    return ("long" if a>b else "short" if b>a else None),max(a,b),len(votes)
def generate(summaries,frames,data,report_time):
    core=[]
    for tf in ("4h","2h","1h","30m"):
        s=summaries.get(tf,{})
        if s.get("bull_score",0)>=6:core.append("long")
        elif s.get("bull_score",8)<=2:core.append("short")
    if len(core)<3:return {"direction":"WAIT","reason":"核心周期有效方向不足3个"}
    direction="long" if core.count("long")>=3 else "short" if core.count("short")>=3 else None
    if not direction:return {"direction":"WAIT","reason":"核心周期未达3/4同向"}
    raw=frames.get("15m")
    if raw is None:return {"direction":"WAIT","reason":"15分钟K线缺失"}
    d=indicators(raw);r=d.iloc[-1]
    ok=(r.close>r.kijun and r.tenkan>r.kijun) if direction=="long" else (r.close<r.kijun and r.tenkan<r.kijun)
    if not ok:return {"direction":"WAIT","reason":"15分钟收盘确认未通过"}
    bias,n,total=vote(data)
    if bias!=direction or n<2:return {"direction":"WAIT","reason":f"衍生数据未达2票同向（{n}/{total}）","derivatives_bias":bias}
    entry=float(r.close);risk=float(r.atr10)*1.2
    if not risk>0:return {"direction":"WAIT","reason":"ATR无效"}
    sl=entry-risk if direction=="long" else entry+risk
    tp1=entry+1.5*risk if direction=="long" else entry-1.5*risk
    tp2=entry+2.5*risk if direction=="long" else entry-2.5*risk
    ct=pd.Timestamp(r.close_time).tz_convert("UTC");expiry=ct+pd.Timedelta(hours=4)
    return dict(direction=direction,reason="4个核心周期至少3个同向，15M确认且衍生数据至少2/3同向",signal_id=f"{direction}_{ct.strftime('%Y%m%dT%H%M%SZ')}",created_bjt=report_time,closed_candle_utc=ct.isoformat(),entry=entry,stop_loss=sl,take_profit_1=tp1,take_profit_2=tp2,risk_per_unit=risk,confirm_rule="15M close/Kijun + Tenkan/Kijun同方向",expiry_utc=expiry.isoformat(),status="OPEN",outcome="OPEN",exit_time_utc="",exit_price="",bars_held="",result_r="")
def read(path=FILE):
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        with path.open("w",newline="",encoding="utf-8") as f:csv.DictWriter(f,fieldnames=FIELDS).writeheader()
    with path.open(newline="",encoding="utf-8") as f:return list(csv.DictReader(f))
def write(rows,path=FILE):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader()
        for row in rows:w.writerow({k:row.get(k,"") for k in FIELDS})
def evaluate(rows,bars):
    if bars is None:return rows
    for s in rows:
        if s.get("outcome")!="OPEN":continue
        entry=pd.Timestamp(s["closed_candle_utc"]);expiry=pd.Timestamp(s["expiry_utc"]);sl=float(s["stop_loss"]);tp=float(s["take_profit_1"]);side=s["direction"]
        future=bars[bars.open_time>entry].sort_values("open_time")
        for i,b in enumerate(future.itertuples(index=False),1):
            t=pd.Timestamp(b.open_time)
            if t>expiry:break
            stop=(b.low<=sl) if side=="long" else (b.high>=sl)
            target=(b.high>=tp) if side=="long" else (b.low<=tp)
            if stop and target:target=False
            if stop or target:
                s.update(outcome="LOSS" if stop else "WIN",status="CLOSED",exit_time_utc=t.isoformat(),exit_price=sl if stop else tp,bars_held=i,result_r=-1 if stop else 1.5);break
        if s["outcome"]=="OPEN" and pd.Timestamp.now(tz="UTC")>=expiry:s.update(outcome="EXPIRED",status="CLOSED",result_r=0)
    return rows
def stats(rows):
    w=sum(x.get("outcome")=="WIN" for x in rows);l=sum(x.get("outcome")=="LOSS" for x in rows);e=sum(x.get("outcome")=="EXPIRED" for x in rows);o=sum(x.get("outcome")=="OPEN" for x in rows)
    resolved=w+l;rs=[float(x["result_r"]) for x in rows if x.get("outcome") in ("WIN","LOSS")]
    return dict(total=len(rows),wins=w,losses=l,expired=e,open=o,resolved=resolved,win_rate=100*w/resolved if resolved else None,net_r=sum(rs))
