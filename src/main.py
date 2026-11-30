from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import os, json
import matplotlib.pyplot as plt
from sol_engine import TIMEFRAMES, fetch_klines, fetch_derivatives, summarize, indicators

SYMBOL = os.getenv("SYMBOL", "SOLUSDT")
OUT = Path("output")
OUT.mkdir(exist_ok=True)

def run():
    report_time = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
    report = {"symbol":SYMBOL, "report_time_bjt":report_time, "timeframes":{}, "derivatives":{}, "warnings":[]}
    frames = {}
    for tf in TIMEFRAMES:
        try:
            data = fetch_klines(SYMBOL, tf, 500)
            frames[tf] = data
            report["timeframes"][tf] = summarize(data)
            if len(data) < 120:
                report["warnings"].append(f"{tf}: closed-candle history short ({len(data)})")
        except Exception as error:
            report["timeframes"][tf] = {"error":str(error)}
            report["warnings"].append(f"{tf} failed: {error}")
    report["derivatives"] = fetch_derivatives(SYMBOL)
    if not any("close" in item for item in report["timeframes"].values()):
        raise RuntimeError("All candle requests failed. Check Binance API/network access.")
    (OUT/"analysis.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    fig, axes = plt.subplots(max(1,len(frames)), 1, figsize=(12,3*max(1,len(frames))), constrained_layout=True)
    if len(frames)==1: axes=[axes]
    for ax, (tf, frame) in zip(axes, frames.items()):
        frame = indicators(frame)
        ax.plot(frame.open_time, frame.close, label="Close")
        for col in ("ema9","ema21","ema55","kijun"):
            ax.plot(frame.open_time, frame[col], label=col.upper(), linewidth=.8)
        ax.set_title(f"{SYMBOL} {tf} | {frame.close.iloc[-1]:.3f}")
        ax.grid(alpha=.2); ax.legend(ncol=5, fontsize=8)
    fig.savefig(OUT/"multi_tf_chart.png", dpi=140); plt.close(fig)
    lines = ["# SOLUSDT 七指标协同 V2.0 — 初始工程测试", f"北京时间：{report_time}",
             "", "> 仅研究与工程测试；不自动交易。只采用已收盘K线。", "",
             "## 多周期概览", "|周期|收盘价|偏向|多分/8|RSI14|ADX|MACD柱|",
             "|---|---:|---|---:|---:|---:|---:|"]
    for tf in TIMEFRAMES:
        x = report["timeframes"].get(tf, {})
        if "error" in x:
            lines.append(f"|{tf}|—|接口错误|—|—|—|—|")
        else:
            lines.append(f"|{tf}|{x['close']:.4f}|{x['bias']}|{x['bull_score']}|{x['rsi14']}|{x['adx']}|{x['macd_hist']}|")
    lines += ["", "## 衍生品接口检查"]
    for key, value in report["derivatives"].items():
        status = "请求失败" if isinstance(value,dict) and "error" in value else "已取得响应"
        lines.append(f"- {key}: {status}")
    lines += ["", "## 数据警告"] + [f"- {warning}" for warning in report["warnings"]]
    lines += ["", "## 图表", "多周期趋势图见附件 multi_tf_chart.png。",
              "", "## 当前版本边界", "- 本版本仅完成数据获取、初步指标、多周期摘要和图表。",
              "- 入场观察区、15分钟收盘确认、止盈止损和信号回测尚未实现。",
              "- Supertrend及DMI/ADX计算需与独立实现进一步核验，当前报告不作为交易执行依据。"]
    (OUT/"report.md").write_text("\\n".join(lines), encoding="utf-8")
    print(f"Generated report for {SYMBOL}; TFs={list(frames)}; warnings={len(report['warnings'])}")

if __name__ == "__main__":
    run()
