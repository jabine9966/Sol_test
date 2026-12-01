from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import os,json
import matplotlib.pyplot as plt
import pandas as pd
from sol_engine import TIMEFRAMES,fetch_klines,fetch_derivatives,summarize,indicators
from signals import generate,read,write,evaluate,stats
SYMBOL=os.getenv("SYMBOL","SOLUSDT");OUT=Path("output");OUT.mkdir(exist_ok=True)
ASSETS=Path("docs/report-assets");ASSETS.mkdir(parents=True,exist_ok=True)
def chart_derivatives(data,path):
    fig,ax=plt.subplots(5,1,figsize=(11,12),constrained_layout=True)
    rows=data.get("taker_volume",[])
    if rows and len(rows[0])>=3:
        t=pd.to_datetime([int(x[0]) for x in rows],unit="ms",utc=True);ax[0].plot(t,[float(x[1]) for x in rows],label="Sell");ax[0].plot(t,[float(x[2]) for x in rows],label="Buy");ax[0].legend()
    ax[0].set_title("Taker Buy / Sell Volume")
    for a,key,title in zip(ax[1:],("oi_history","global_long_short","top_trader_position_ratio","funding"),("OI history","Global L/S account ratio","Top trader position L/S","Funding rate")):
        rows=data.get(key,[])
        if rows and isinstance(rows[0],(list,tuple)) and len(rows)>1:
            a.plot(pd.to_datetime([int(x[0]) for x in rows],unit="ms",utc=True),[float(x[-1]) for x in rows])
        elif rows and isinstance(rows[0],dict):
            v=rows[0].get("fundingRate"); 
            if v is not None:a.bar([title],[float(v)])
        a.set_title(title);a.grid(alpha=.2)
    fig.suptitle("OKX SOLUSDT Derivatives Dashboard");fig.savefig(path,dpi=130);plt.close(fig)
def run():
    tm=datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
    report=dict(symbol=SYMBOL,exchange="OKX",report_time_bjt=tm,status="ok",timeframes={},derivatives={},warnings=[],diagnostics=[])
    frames={}
    for tf in TIMEFRAMES:
        try:
            df=fetch_klines(SYMBOL,tf,300);frames[tf]=df;report["timeframes"][tf]=summarize(df)
        except Exception as e:report["timeframes"][tf]={"error":str(e)};report["warnings"].append(f"{tf} error: {e}")
    report["derivatives"]=fetch_derivatives(SYMBOL)
    records=read()
    if "15m" in frames:records=evaluate(records,frames["15m"])
    sig=generate(report["timeframes"],frames,report["derivatives"],tm)
    if sig.get("direction") in ("long","short") and not any(x.get("signal_id")==sig["signal_id"] for x in records):records.append(sig)
    write(records);report["signal"]=sig;report["signal_stats"]=stats(records)
    if not frames:report["status"]="data_fetch_failed"
    (OUT/"analysis.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if frames:
        fig,axes=plt.subplots(len(frames),1,figsize=(11,3*len(frames)),constrained_layout=True)
        if len(frames)==1:axes=[axes]
        for a,(tf,df) in zip(axes,frames.items()):
            d=indicators(df);a.plot(d.open_time,d.close,label="Close")
            for c in ("ema9","ema21","ema55","kijun","ma20","ma60"):a.plot(d.open_time,d[c],label=c.upper(),linewidth=.8)\n            a.plot(d.open_time,d.bb_upper,label="BB Upper",linewidth=.8,linestyle="--");a.plot(d.open_time,d.bb_mid,label="BB Mid",linewidth=.8,linestyle=":");a.plot(d.open_time,d.bb_lower,label="BB Lower",linewidth=.8,linestyle="--");a.fill_between(d.open_time,d.bb_lower,d.bb_upper,alpha=.08)
            a.set_title(f"{tf} | {d.close.iloc[-1]:.3f} | bull {report['timeframes'][tf].get('bull_score')}/8");a.legend(ncol=4,fontsize=7);a.grid(alpha=.2)
        fig.savefig(OUT/"multi_tf_chart.png",dpi=135);fig.savefig(ASSETS/"multi_tf_latest.png",dpi=135);plt.close(fig)
    if report["derivatives"]:chart_derivatives(report["derivatives"],OUT/"derivatives_dashboard.png");chart_derivatives(report["derivatives"],ASSETS/"derivatives_latest.png")
    L=["# SOLUSDT 七指标协同 V2.0 — OKX 自动报告",f"北京时间：{tm}",f"数据源：OKX 永续（{SYMBOL}）","状态："+("成功" if report["status"]=="ok" else "行情数据失败"),"","> 仅研究，不自动交易；仅采用已收盘K线。","","## 多周期概览","|周期|收盘价|偏向|多分/8|RSI|ADX|MACD柱|MA20|MA60|BB上轨|BB中轨|BB下轨|","|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for tf in TIMEFRAMES:
        x=report["timeframes"].get(tf,{})
        L.append(f"|{tf}|{x.get('close',0):.4f}|{x.get('bias','接口错误')}|{x.get('bull_score','—')}|{x.get('rsi14',0):.2f}|{x.get('adx',0):.2f}|{x.get('macd_hist',0):.5f}|{x.get('ma20',0):.4f}|{x.get('ma60',0):.4f}|{x.get('bb_upper',0):.4f}|{x.get('bb_mid',0):.4f}|{x.get('bb_lower',0):.4f}|")
    L+=["","## 衍生数据接口","|数据项|状态|","|---|---|"]
    for k,v in report["derivatives"].items():L.append(f"|{k}|{'失败' if isinstance(v,dict) and 'error' in v else '成功' if v else '无数据'}|")
    L+=["","## 图表","![多周期技术分析](docs/report-assets/multi_tf_latest.png)","","![衍生数据仪表盘](docs/report-assets/derivatives_latest.png)","","## 交易指令"]
    if sig["direction"] in ("long","short"):
        L += [f"**{('做多' if sig['direction']=='long' else '做空')}**",f"- 入场参考：{sig['entry']:.4f}",f"- 止损：{sig['stop_loss']:.4f}",f"- TP1：{sig['take_profit_1']:.4f}（1.5R）",f"- TP2：{sig['take_profit_2']:.4f}（2.5R）","- 有效期：4小时",f"- 规则：{sig['reason']}"]
    else:L+=["**WAIT / 观望**",f"- 原因：{sig.get('reason','信号不足')}"]
    s=report["signal_stats"];wr=f"{s['win_rate']:.2f}%" if s["win_rate"] is not None else "暂无已结算样本"
    L+=["","## 信号记录与累计统计","- TP1先触及为胜，止损先触及为负；同一15M K线同时触及按止损计；4小时到期不计胜率。",f"- 累计信号：{s['total']}",f"- 已结算：{s['resolved']}（胜{s['wins']} / 负{s['losses']}）",f"- 胜率：{wr}",f"- 过期：{s['expired']}；未结算：{s['open']}",f"- 累计净R：{s['net_r']:.2f}R","- 持续记录：[data/trade_signals.csv](data/trade_signals.csv)",""]
    if records:
        L+=["|北京时间|方向|入场|SL|TP1|结果|R|","|---|---|---:|---:|---:|---|---:|"]
        for r in records[-10:]:L.append(f"|{r.get('created_bjt','')}|{r.get('direction','')}|{float(r.get('entry') or 0):.4f}|{float(r.get('stop_loss') or 0):.4f}|{float(r.get('take_profit_1') or 0):.4f}|{r.get('outcome','')}|{r.get('result_r','')}|")
    L+=["","## 规则摘要","- 信号：4H/2H/1H/30M至少3周期同向；15M收盘确认；衍生数据3项至少2项同向。","- 入场为确认收盘价；SL=1.2×ATR10，TP1=1.5R、TP2=2.5R，4小时追踪。","- 胜率只统计已结算WIN/LOSS；OPEN与EXPIRED排除。此为前向观察，尚非完整历史回测。"]
    (OUT/"report.md").write_text("\n".join(L),encoding="utf-8")
    print(f"OK status={report['status']} signal={sig['direction']} records={len(records)} winrate={wr}")
    return report
if __name__=="__main__":
    r=run()
    if r["status"]!="ok":raise SystemExit(2)
