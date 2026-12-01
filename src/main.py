from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import os, json
import matplotlib.pyplot as plt
from sol_engine import TIMEFRAMES, fetch_klines, fetch_derivatives, summarize, indicators

SYMBOL=os.getenv("SYMBOL","SOLUSDT")
OUT=Path("output"); OUT.mkdir(exist_ok=True)

def run():
    report_time=datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
    report={"symbol":SYMBOL,"exchange":"OKX","report_time_bjt":report_time,"status":"ok","timeframes":{},"derivatives":{},"warnings":[],"diagnostics":[]}
    frames={}
    for tf in TIMEFRAMES:
        try:
            data=fetch_klines(SYMBOL,tf,300)
            frames[tf]=data
            report["timeframes"][tf]=summarize(data)
            if len(data)<120: report["warnings"].append(f"{tf}: closed-candle history short ({len(data)})")
        except Exception as error:
            err=str(error); report["timeframes"][tf]={"error":err}
            report["warnings"].append(f"{tf} failed: {err}"); report["diagnostics"].append(f"{tf} candle request failure: {err}")
    report["derivatives"]=fetch_derivatives(SYMBOL)
    if not frames:
        report["status"]="data_fetch_failed"
        report["warnings"].append("No timeframe returned candle data. Diagnostic-only report; no technical analysis was produced.")
    (OUT/"analysis.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    if frames:
        fig,axes=plt.subplots(len(frames),1,figsize=(12,3*len(frames)),constrained_layout=True)
        if len(frames)==1: axes=[axes]
        for ax,(tf,frame) in zip(axes,frames.items()):
            frame=indicators(frame)
            ax.plot(frame.open_time,frame.close,label="Close")
            for col in ("ema9","ema21","ema55","kijun"): ax.plot(frame.open_time,frame[col],label=col.upper(),linewidth=.8)
            ax.set_title(f"{SYMBOL} {tf} | {frame.close.iloc[-1]:.3f}")
            ax.grid(alpha=.2); ax.legend(ncol=5,fontsize=8)
        fig.savefig(OUT/"multi_tf_chart.png",dpi=140); plt.close(fig)
    else:
        (OUT/"diagnostic.txt").write_text("\n".join(report["diagnostics"]),encoding="utf-8")
    lines=["# SOLUSDT 七指标协同 V2.0 — OKX 自动运行报告",f"北京时间：{report_time}",f"数据源：OKX 永续合约（{SYMBOL}）",f"运行状态：{'成功' if report['status']=='ok' else '行情获取失败（诊断报告）'}",""," > 仅研究与工程测试；不自动交易。只采用已收盘K线。","",
    "## 多周期概览","|周期|收盘价|偏向|多分/8|RSI14|ADX|MACD柱|","|---|---:|---|---:|---:|---:|---:|"]
    for tf in TIMEFRAMES:
        x=report["timeframes"].get(tf,{})
        if "error" in x: lines.append(f"|{tf}|—|接口错误|—|—|—|—|")
        else: lines.append(f"|{tf}|{x.get('close',float('nan')):.4f}|{x.get('bias','—')}|{x.get('bull_score','—')}|{x.get('rsi14','—')}|{x.get('adx','—')}|{x.get('macd_hist','—')}|")
    lines += ["","## 衍生品接口检查"]
    for key,val in report["derivatives"].items():
        if isinstance(val,dict) and "error" in val:
            status="请求失败"
        elif val is None or val==[]:
            status="请求成功，但无数据"
        else:
            status="请求成功"
        lines.append(f"- {key}: {status}")
        if isinstance(val,dict) and "error" in val:
            lines.append(f"  - 错误详情: {val['error']}")
        elif isinstance(val,list) and val:
            lines.append(f"  - 最新响应样本: {json.dumps(val[0],ensure_ascii=False)[:240]}")
    lines += ["","## 运行诊断"]+[f"- {w}" for w in report["warnings"]]
    if report["diagnostics"]: lines += ["","### API错误明细"]+[f"- {d}" for d in report["diagnostics"]]
    lines += ["","## 图表","多周期趋势图见附件 multi_tf_chart.png。" if frames else "本次未生成行情图；详见 API 错误明细及 output/diagnostic.txt。","","## 当前版本边界","- 当前版本完成 OKX 数据获取、指标摘要、多周期图表。","- OKX K线不包含 Binance 的 taker-buy 字段；taker-volume 使用独立衍生接口尝试获取。","- 入场观察区、15分钟收盘确认、止盈止损和信号回测尚未实现。","- Supertrend及DMI/ADX计算需与独立实现进一步核验。"]
    (OUT/"report.md").write_text("\n".join(lines),encoding="utf-8")
    print(f"Generated {report['status']} OKX report for {SYMBOL}; TFs={list(frames)}; warnings={len(report['warnings'])}")
    return report

if __name__=="__main__":
    result=run()
    if result["status"]!="ok": raise SystemExit(2)
