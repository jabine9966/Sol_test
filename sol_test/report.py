"""README report writer: market summary and strategy statistics only."""
from __future__ import annotations
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any
from .config import REPORT_PATH, TIMEFRAMES

BEIJING = ZoneInfo("Asia/Shanghai")


def _trend_label(value: str) -> str:
    return {"bullish": "偏多", "bearish": "偏空", "neutral": "中性/震荡", "insufficient_data": "数据不足"}.get(value, "数据不足")


def render_report(summaries: dict[str, Any], derivatives: dict[str, Any], strategy_stats: list[dict[str, Any]] | None = None,
                 run_status: dict[str, Any] | None = None) -> str:
    now = datetime.now(timezone.utc).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
    trends = [summaries.get(tf, {}).get("trend", "insufficient_data") for tf in TIMEFRAMES]
    valid = [t for t in trends if t != "insufficient_data"]
    overall = "偏多" if valid and valid.count("bullish") > valid.count("bearish") else (
        "偏空" if valid and valid.count("bearish") > valid.count("bullish") else "震荡/方向分歧")
    lines = ["# SOL 永续策略研究报告", "", f"> 更新时间：北京时间 {now}", "", "## 一、当前市场综述", "",
             f"**市场总体状态：{overall}**", "", "### 多周期行情状态", "",
             "| 周期 | 市场状态 | 最新收盘变化 |", "|---|---|---:|"]
    for tf in TIMEFRAMES:
        s = summaries.get(tf, {})
        ch = s.get("change_pct")
        change = f"{ch:+.2f}%" if isinstance(ch, (int, float)) else "—"
        lines.append(f"| {tf} | {_trend_label(s.get('trend','insufficient_data'))} | {change} |")
    lines += ["", "### 衍生数据与变化", ""]
    funding = derivatives.get("funding_rate", [])
    oi = derivatives.get("open_interest", [])
    ticker = derivatives.get("ticker", [])
    funding_rate = funding[0].get("fundingRate") if funding else None
    funding_text = f"当前资金费率：{float(funding_rate)*100:.4f}%" if funding_rate is not None else "资金费率：数据暂不可用"
    oi_text = "持仓量：数据暂不可用"
    if oi:
        oi_value = oi[0].get("oiCcy") or oi[0].get("oi")
        oi_text = f"持仓量：{oi_value}（当前快照，变化趋势待历史积累）"
    price_text = "最新价格：数据暂不可用"
    if ticker:
        last = ticker[0].get("last")
        if last:
            price_text = f"最新价格：{last}"
    lines += [f"- {price_text}", f"- {funding_text}", f"- {oi_text}",
              "- 衍生数据多周期变化：历史样本积累后再提供5m、15m、30m、1H、2H变化对比。", "",
              "### 简要结论", "",
              "当前结论基于本次采集的多周期行情与衍生数据快照；历史变化样本不足时不做趋势推断。", "",
              "## 二、各策略信号与概率统计", ""]
    stats = strategy_stats or []
    if not stats:
        lines += ["当前尚未注册启用的策略插件。策略开发并积累样本后，将展示多空独立信号、TP/SL/失效统计、胜率及概率。", ""]
    else:
        lines += ["| 策略 | 周期 | 多头样本/胜率 | 空头样本/胜率 | TP概率 | SL概率 | 失效数 | 待审 |",
                  "|---|---|---:|---:|---:|---:|---:|---:|"]
        for st in stats:
            lines.append(f"| {st.get('name','—')} | {st.get('timeframe','—')} | {st.get('long_summary','—')} | {st.get('short_summary','—')} | {st.get('tp_probability','—')} | {st.get('sl_probability','—')} | {st.get('expired','—')} | {st.get('pending','—')} |")
        lines.append("")
    if run_status:
        state = "正常" if run_status.get("ok") else "存在异常"
        lines += [f"> 数据状态：{state}；说明：{run_status.get('note','无')}", ""]
    return "\n".join(lines).rstrip() + "\n"


def write_report(*args: Any, **kwargs: Any) -> str:
    content = render_report(*args, **kwargs)
    REPORT_PATH.write_text(content, encoding="utf-8")
    return content
