"""README report writer: market overview and independent strategy statistics."""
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
EMA_LABEL = {"bullish": "偏多排列", "bearish": "偏空排列", "mixed": "交错", "unavailable": "数据不足"}
ST_LABEL = {"bullish": "偏多", "bearish": "偏空", "unavailable": "数据不足"}
DMI_LABEL = {"bullish": "多方占优", "bearish": "空方占优", "neutral": "均衡", "bullish_strong": "多方强势", "bearish_strong": "空方强势", "unavailable": "数据不足"}

def _label(mapping: dict[str, str], value: str) -> str:
    return mapping.get(value, "数据不足")

def _overall_state(trends: list[str]) -> str:
    valid = [t for t in trends if t != "insufficient_data"]
    if not valid:
        return "数据不足"
    bull, bear, neutral = valid.count("bullish"), valid.count("bearish"), valid.count("neutral")
    if bull >= max(2, len(valid) / 2) and bull > bear:
        return "偏多"
    if bear >= max(2, len(valid) / 2) and bear > bull:
        return "偏空"
    if neutral >= len(valid) / 2:
        return "震荡"
    return "多周期分歧"

def _pct(value: float | None) -> str:
    return f"{value * 100:.1f}%" if isinstance(value, (int, float)) else "—"

def render_report(summaries: dict[str, Any], derivatives: dict[str, Any],
                 strategy_stats: list[dict[str, Any]] | None = None,
                 run_status: dict[str, Any] | None = None,
                 derivatives_windows: dict[str, dict[str, Any]] | None = None,
                 strategy_market_states: list[dict[str, Any]] | None = None,
                 active_signals: list[dict[str, Any]] | None = None) -> str:
    now = datetime.now(timezone.utc).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
    windows = derivatives_windows or {}
    lines = ["# SOL 永续策略研究报告", "", f"> 更新时间：北京时间 {now}", "",
             "## 一、衍生数据变化与市场综述", "",
             "本部分不再展示多周期技术指标状态，重点观察价格、持仓及衍生品资金行为在不同窗口的变化，并据此总结市场。", "",
             "### 多粒度衍生数据变化", "",
             "| 窗口 | 价格变化 | 持仓量变化 | 资金费率变化 | 当前资金费率 |", "|---|---:|---:|---:|---:|"]
    for tf in TIMEFRAMES:
        row = windows.get(tf, {})
        if row.get("status") != "ok":
            lines.append(f"| {tf} | 数据不足 | 数据不足 | 数据不足 | 数据不足 |")
            continue
        price_change = row.get("price_change_pct")
        oi_change = row.get("oi_usd_change_pct", row.get("oi_coin_change_pct", row.get("oi_contracts_change_pct")))
        funding_change = row.get("funding_rate_change_abs")
        price_text = f"{price_change:+.2f}%" if price_change is not None else "—"
        oi_text = f"{oi_change:+.2f}%" if oi_change is not None else "—"
        funding_change_text = f"{funding_change*10000:+.2f} bps" if funding_change is not None else "—"
        current_funding = row.get("current_funding_rate")
        funding_text = f"{current_funding*100:.4f}%" if current_funding is not None else "—"
        lines.append(f"| {tf} | {price_text} | {oi_text} | {funding_change_text} | {funding_text} |")
    usable_windows = [row for row in windows.values() if row.get("status") == "ok"]
    joint = []
    funding_changes = []
    for row in usable_windows:
        price_delta = row.get("price_change_pct")
        oi_delta = row.get("oi_usd_change_pct", row.get("oi_coin_change_pct", row.get("oi_contracts_change_pct")))
        if price_delta is not None and oi_delta is not None:
            joint.append((price_delta, oi_delta))
        fc = row.get("funding_rate_change_abs")
        if fc is not None:
            funding_changes.append(fc)
    if not joint:
        derivative_summary = "历史采样尚不足以形成价格与持仓量的多窗口变化结论。"
        market_bias = "暂无法判断"
    else:
        price_up = sum(p > 0 for p, _ in joint)
        price_down = sum(p < 0 for p, _ in joint)
        oi_up = sum(o > 0 for _, o in joint)
        oi_down = sum(o < 0 for _, o in joint)
        both_up = sum(p > 0 and o > 0 for p, o in joint)
        both_down = sum(p < 0 and o < 0 for p, o in joint)
        market_bias = "偏多" if price_up > price_down and oi_up >= oi_down else ("偏空" if price_down > price_up and oi_down >= oi_up else "震荡/分歧")
        derivative_summary = (f"可用窗口中价格上涨/下跌 {price_up}/{price_down} 个，持仓量增加/减少 {oi_up}/{oi_down} 个；"
                             f"价格与持仓同步上升 {both_up} 个窗口、同步下降 {both_down} 个窗口。")
    funding_direction = "资金费率变化数据不足"
    if funding_changes:
        avg_fc = sum(funding_changes) / len(funding_changes)
        funding_direction = "资金费率整体上升" if avg_fc > 0 else ("资金费率整体下降" if avg_fc < 0 else "资金费率整体持平")
    funding = derivatives.get("funding_rate", [])
    oi = derivatives.get("open_interest", [])
    ticker = derivatives.get("ticker", [])
    funding_rate = funding[0].get("fundingRate") if funding else None
    oi_value = (oi[0].get("oiCcy") or oi[0].get("oi")) if oi else None
    latest_price = ticker[0].get("last") if ticker else None
    lines += ["", "### 市场简要判断", "",
              f"- **综合倾向：{market_bias}**",
              f"- **价格与持仓关系：** {derivative_summary}",
              f"- **资金费率：** {funding_direction}；当前值 {float(funding_rate)*100:.4f}%" if funding_rate is not None else f"- **资金费率：** {funding_direction}；当前值暂不可用",
              f"- **最新价格：** {latest_price if latest_price is not None else '暂不可用'}",
              f"- **最新持仓量：** {oi_value if oi_value is not None else '暂不可用'}",
              "- **数据说明：** 本次报告的衍生数据采集范围目前包括价格、持仓量与资金费率；主动买卖量、多空账户比及大户多空比待接入对应数据接口。", "",
              "### 当前策略信号", ""]

    current_states = strategy_market_states or []
    if current_states:
        lines += ["| 策略 | 周期 | 当前方向/状态 |", "|---|---|---|"]
        for state in current_states:
            lines.append(f"| {state.get('name','—')} | {state.get('timeframe','—')} | {state.get('direction_state','暂无信号')} |")
        lines.append("")
    else:
        lines += ["当前没有已启用策略插件或策略信号。", ""]
    lines += ["### 衍生数据及变化", "",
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
    usable_windows = [row for row in windows.values() if row.get("status") == "ok"]
    joint = []
    for row in usable_windows:
        price_delta = row.get("price_change_pct")
        oi_delta = row.get("oi_usd_change_pct", row.get("oi_coin_change_pct", row.get("oi_contracts_change_pct")))
        if price_delta is not None and oi_delta is not None:
            joint.append((price_delta, oi_delta))
    if not joint:
        derivative_summary = "衍生数据历史采样尚不足以形成价格与持仓量的多窗口变化结论。"
    else:
        price_up = sum(p > 0 for p, _ in joint)
        price_down = sum(p < 0 for p, _ in joint)
        oi_up = sum(o > 0 for _, o in joint)
        oi_down = sum(o < 0 for _, o in joint)
        both_up = sum(p > 0 and o > 0 for p, o in joint)
        both_down = sum(p < 0 and o < 0 for p, o in joint)
        derivative_summary = (f"在可用的{len(joint)}个窗口中，价格上涨/下跌分别{price_up}/{price_down}个，"
                             f"持仓量增加/减少分别{oi_up}/{oi_down}个；价格与持仓量同步上升{both_up}个窗口、同步下降{both_down}个窗口。")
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
              f"多周期结构总体{overall}；当前策略信号方向已独立列示。{derivative_summary}变化样本不足的窗口已标记，不做推断。", "",
              "## 二、各策略信号与概率统计", "", "### 当前待审信号", ""]
    active = active_signals or []
    if active:
        lines += ["| 策略 | 周期 | 方向 | 信号角色 | 状态 | 信号时间 | 入场/触发价 | TP | SL | 有效截止 |",
                  "|---|---|---|---|---|---|---:|---:|---:|---|"]
        status_labels = {"WAITING_ENTRY":"等待入场", "IN_POSITION":"持仓审查中", "ENTRY_TRIGGERED":"已入场"}
        for sig in active:
            if sig.get("signal_role") in {"TP", "SL"} and sig.get("status") == "WAITING_ENTRY":
                sig["status_label"] = "等待TP/SL触发"
        for sig in active[:20]:
            signal_time = datetime.fromtimestamp(int(sig["signal_timestamp_ms"]) / 1000, timezone.utc).astimezone(BEIJING).strftime("%m-%d %H:%M")
            role = sig.get("signal_role", "ENTRY")
            rule = sig.get("entry_rule") or {}
            entry = sig.get("entry_price") if sig.get("entry_price") is not None else rule.get("trigger_price", sig.get("signal_price"))
            deadline = sig.get("evaluation_deadline_ms") if sig.get("status") == "IN_POSITION" else sig.get("entry_deadline_ms")
            deadline_text = datetime.fromtimestamp(int(deadline) / 1000, timezone.utc).astimezone(BEIJING).strftime("%m-%d %H:%M") if deadline else "—"
            lines.append(f"| {sig.get('name',sig.get('strategy_id','—'))} | {sig.get('timeframe','—')} | {sig.get('direction','—')} | {role} | {sig.get('status_label',status_labels.get(sig.get('status',''),sig.get('status','—')))} | {signal_time} | {entry if entry is not None else '—'} | {sig.get('take_profit','—')} | {sig.get('stop_loss','—')} | {deadline_text} |")
        lines.append("")
    else:
        lines += ["当前没有待审信号。", ""]
    lines += ["### 累计概率与胜率", ""]
    stats = strategy_stats or []
    if not stats:
        lines += ["当前尚未注册启用的策略插件。策略开发并积累样本后，将展示多空独立信号、TP/SL/失效统计、胜率及概率。", ""]
    else:
        lines += ["| 策略 | 版本 | 周期 | 信号角色 | 方向 | 样本 | 入场触发 | 触发率 | TP | SL | 入场失效 | TP/SL失效 | TP概率 | SL概率 | 失效概率 | 胜率 | 歧义 | 数据不可用 | 待审 |",
                  "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for st in stats:
            lines.append(f"| {st.get('name',st.get('strategy_id','—'))} | {st.get('version','—')} | {st.get('timeframe','—')} | {st.get('role','ENTRY')} | {st.get('direction','—')} | {st.get('signals',0)} | {st.get('entry_triggered',0)} | {_pct(st.get('entry_trigger_rate')) if st.get('role') == 'ENTRY' else '—'} | {st.get('tp',0)} | {st.get('sl',0)} | {st.get('entry_expired',0)} | {st.get('outcome_expired',0)} | {_pct(st.get('tp_probability'))} | {_pct(st.get('sl_probability'))} | {_pct(st.get('expired_probability'))} | {_pct(st.get('win_rate'))} | {st.get('ambiguous',0)} | {st.get('data_unavailable',0)} | {st.get('pending',0)} |")
        lines.append("")
    if run_status:
        state = "正常" if run_status.get("ok") else "存在异常"
        lines += [f"> 数据状态：{state}；说明：{run_status.get('note','无')}", ""]
    lines += ["", "---", "", "## 自动运行与项目说明", "", "- 自动监测：GitHub Actions 每15分钟执行一次（北京时间每小时 :01、:16、:31、:46）。", "- 每次运行先执行单元测试；测试失败时不会启动行情采集。", "- 仅使用 OKX 公共行情接口，不需要 API Key，不包含任何交易下单功能。", "- 信号账本、事件记录、统计数据、滚动24小时衍生样本及采集器冷却状态会跨运行保存到仓库。", "- 临时行情缓存和请求审计文件不提交；采集限速与重试保护由中央采集器统一控制。", "- 手动运行：`python -m sol_test`；单元测试：`python -m unittest discover -s sol_test/tests -v`。", ""]
    return "\n".join(lines).rstrip() + "\n"
def write_report(*args: Any, **kwargs: Any) -> str:
    content = render_report(*args, **kwargs)
    REPORT_PATH.write_text(content, encoding="utf-8")
    return content
