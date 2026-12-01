"""README report writer: market overview and strategy statistics only."""
from __future__ import annotations
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any
from .config import REPORT_PATH, TIMEFRAMES

BEIJING = ZoneInfo("Asia/Shanghai")
TREND_LABEL = {"bullish": "偏多", "bearish": "偏空", "neutral": "震荡", "insufficient_data": "数据不足"}
RSI_LABEL = {"positive": "偏强", "negative": "偏弱", "neutral": "中性", "overbought": "偏热", "oversold": "偏冷", "unavailable": "数据不足"}
MACD_LABEL = {"positive": "动能偏正", "negative": "动能偏负", "neutral": "动能中性", "unavailable": "数据不足"}
BB_LABEL = {"above_upper": "突破上轨", "below_lower": "跌破下轨", "upper_half": "中轨上方", "lower_half": "中轨下方", "unavailable": "数据不足"}

def _label(mapping: dict[str, str], value: str) -> str:
    return mapping.get(value, "数据不足")

def _overall_state(trends: list[str]) -> str:
    valid = [t for t in trends if t != "insufficient_data"]
    if not valid:
        return "数据不足"
    bullish, bearish, neutral = valid.count("bullish"), valid.count("bearish"), valid.count("neutral")
    if bullish >= max(2, len(valid) / 2) and bullish > bearish:
        return "偏多"
    if bearish >= max(2, len(valid) / 2) and bearish > bullish:
        return "偏空"
    if neutral >= len(valid) / 2:
        return "震荡"
    return "多周期分歧"

def render_report(summaries: dict[str, Any], derivatives: dict[str, Any],
                 strategy_stats: list[dict[str, Any]] | None = None,
                 run_status: dict[str, Any] | None = None,
                 derivatives_windows: dict[str, dict[str, Any]] | None = None) -> str:
    now = datetime.now(timezone.utc).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
    trends = [summaries.get(tf, {}).get("trend", "insufficient_data") for tf in TIMEFRAMES]
    overall = _overall_state(trends)
    lines = ["# SOL 永续策略研究报告", "", f"> 更新时间：北京时间 {now}", "",
             "## 一、当前市场综述", "", f"**市场总体状态：{overall}**", "",
             "### 多周期行情状态", "",
             "| 周期 | 结构方向 | RSI状态 | MACD动能 | 布林位置 | 收盘变化 |",
             "|---|---|---|---|---|---:|"]
    for tf in TIMEFRAMES:
        s = summaries.get(tf, {})
        ch = s.get("change_pct")
        change = f"{ch:+.2f}%" if isinstance(ch, (int, float)) else "—"
        lines.append(f"| {tf} | {_label(TREND_LABEL,s.get('trend','insufficient_data'))} | {_label(RSI_LABEL,s.get('rsi_state','unavailable'))} | {_label(MACD_LABEL,s.get('macd_state','unavailable'))} | {_label(BB_LABEL,s.get('bb_position','unavailable'))} | {change} |")
    lines += ["", "### 衍生数据及变化", "",
              "| 时间窗口 | 价格变化 | 持仓量变化 | 资金费率变化 |", "|---|---:|---:|---:|"]
    windows = derivatives_windows or {}
    for tf in TIMEFRAMES:
        row = windows.get(tf, {})
        if row.get("status") != "ok":
            lines.append(f"| {tf} | 数据不足 | 数据不足 | 数据不足 |")
            continue
        price_change = row.get("price_change_pct")
        oi_change = row.get("oi_usd_change_pct", row.get("oi_coin_change_pct", row.get("oi_contracts_change_pct")))
        funding_change = row.get("funding_rate_change_abs")
        price_text = f"{price_change:+.2f}%" if price_change is not None else "—"
        oi_text = f"{oi_change:+.2f}%" if oi_change is not None else "—"
        funding_text = f"{funding_change*10000:+.2f} bps" if funding_change is not None else "—"
        lines.append(f"| {tf} | {price_text} | {oi_text} | {funding_text} |")
    funding = derivatives.get("funding_rate", [])
    oi = derivatives.get("open_interest", [])
    ticker = derivatives.get("ticker", [])
    funding_rate = funding[0].get("fundingRate") if funding else None
    funding_text = f"当前资金费率：{float(funding_rate)*100:.4f}%" if funding_rate is not None else "资金费率：数据暂不可用"
    oi_text = "当前持仓量：数据暂不可用"
    if oi:
        oi_value = oi[0].get("oiCcy") or oi[0].get("oi")
        oi_text = f"当前持仓量（币数）：{oi_value}"
    price_text = "最新价格：数据暂不可用"
    if ticker and ticker[0].get("last"):
        price_text = f"最新价格：{ticker[0]['last']}"
    lines += ["", f"- {price_text}", f"- {funding_text}", f"- {oi_text}", "",
              "### 简要结论", "",
              f"多周期结构总体{overall}；各周期RSI、MACD及布林位置用于辅助识别动能与偏离。衍生数据变化样本不足的窗口已标记，不做推断。", "",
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
