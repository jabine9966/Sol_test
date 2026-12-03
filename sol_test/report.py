"""README report writer: market overview and independent strategy statistics."""
from __future__ import annotations
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from typing import Any
from .config import REPORT_PATH, OPEN_INTEREST_CHART_PATH, TAKER_NET_CHART_PATH, TIMEFRAMES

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

def _price(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return str(value)

def _write_open_interest_chart(windows: dict[str, dict[str, Any]]) -> None:
    """Write a GitHub-renderable SVG comparison of OI percentage changes."""
    labels = ("5m", "15m", "30m", "1H", "2H")
    values = [windows.get(tf, {}).get("oi_usd_change_pct") for tf in labels]
    numeric = [float(v) for v in values if isinstance(v, (int, float))]
    max_abs = max([abs(v) for v in numeric] + [0.1])
    width, height = 900, 360
    left, right, top, bottom = 115, 840, 52, 310
    plot_w = right - left
    zero_x = left + plot_w / 2
    half_w = plot_w / 2
    scale = half_w / max_abs
    rows_y = [90, 138, 186, 234, 282]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             '<rect width="100%" height="100%" fill="#ffffff"/>',
             '<text x="450" y="28" font-size="21" font-family="Arial,sans-serif" text-anchor="middle" fill="#222">SOL 持仓量变化对比 (%)</text>',
             f'<line x1="{zero_x:.1f}" y1="{top}" x2="{zero_x:.1f}" y2="{bottom}" stroke="#777" stroke-width="1.5"/>']
    # Scale markers for symmetric positive/negative comparison.
    for fraction in (-1, -0.5, 0, 0.5, 1):
        x = zero_x + half_w * fraction
        tick = max_abs * fraction
        parts.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}" stroke="#e6e6e6" stroke-width="1"/>')
        parts.append(f'<text x="{x:.1f}" y="48" font-size="12" font-family="Arial,sans-serif" text-anchor="middle" fill="#666">{tick:+.2f}%</text>')
    for tf, value, y in zip(labels, values, rows_y):
        parts.append(f'<text x="72" y="{y+5}" font-size="15" font-family="Arial,sans-serif" text-anchor="end" fill="#333">{tf}</text>')
        if isinstance(value, (int, float)):
            v = float(value)
            x_end = zero_x + v * scale
            x = min(zero_x, x_end)
            bar_width = abs(x_end-zero_x)
            color = "#2e9b63" if v >= 0 else "#d84b4b"
            parts.append(f'<rect x="{x:.1f}" y="{y-12}" width="{max(bar_width,1):.1f}" height="24" rx="3" fill="{color}"/>')
            text_x = x_end + (8 if v >= 0 else -8)
            anchor = "start" if v >= 0 else "end"
            parts.append(f'<text x="{text_x:.1f}" y="{y+5}" font-size="14" font-family="Arial,sans-serif" text-anchor="{anchor}" fill="#222">{v:+.2f}%</text>')
        else:
            parts.append(f'<text x="{zero_x:.1f}" y="{y+5}" font-size="14" font-family="Arial,sans-serif" text-anchor="middle" fill="#777">数据不足</text>')
    parts.append('</svg>')
    OPEN_INTEREST_CHART_PATH.parent.mkdir(parents=True, exist_ok=True)
    OPEN_INTEREST_CHART_PATH.write_text("\n".join(parts), encoding="utf-8")

def _write_taker_net_chart(windows: dict[str, dict[str, Any]]) -> None:
    """Write an SVG comparison of net taker buy/sell volume in USDT."""
    labels = ("5m", "15m", "30m", "1H", "2H")
    values = [windows.get(tf, {}).get("taker_net_volume") for tf in labels]
    numeric = [float(v) for v in values if isinstance(v, (int, float))]
    max_abs = max([abs(v) for v in numeric] + [1.0])
    width, height = 900, 360
    left, right, top, bottom = 115, 840, 52, 310
    zero_x = (left + right) / 2
    half_w = (right - left) / 2
    scale = half_w / max_abs
    rows_y = [90, 138, 186, 234, 282]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="450" y="28" font-size="21" font-family="Arial,sans-serif" text-anchor="middle" fill="#222">主动买卖净量变化对比 (USDT)</text>',
    ]
    for fraction in (-1, -0.5, 0, 0.5, 1):
        x = zero_x + half_w * fraction
        tick = max_abs * fraction
        tick_label = f"{tick / 1e6:+.2f}M" if max_abs >= 1e6 else f"{tick / 1e3:+.0f}K"
        parts.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}" stroke="#e6e6e6"/>')
        parts.append(f'<text x="{x:.1f}" y="48" font-size="12" font-family="Arial,sans-serif" text-anchor="middle" fill="#666">{tick_label}</text>')
    parts.append(f'<line x1="{zero_x:.1f}" y1="{top}" x2="{zero_x:.1f}" y2="{bottom}" stroke="#777" stroke-width="1.5"/>')
    for tf, value, y in zip(labels, values, rows_y):
        parts.append(f'<text x="72" y="{y+5}" font-size="15" font-family="Arial,sans-serif" text-anchor="end" fill="#333">{tf}</text>')
        if isinstance(value, (int, float)):
            v = float(value)
            x_end = zero_x + v * scale
            x = min(zero_x, x_end)
            bar_width = abs(x_end - zero_x)
            color = "#2e9b63" if v >= 0 else "#d84b4b"
            parts.append(f'<rect x="{x:.1f}" y="{y-12}" width="{max(bar_width,1):.1f}" height="24" rx="3" fill="{color}"/>')
            value_label = f"{v / 1e6:+.2f}M" if abs(v) >= 1e6 else f"{v / 1e3:+.1f}K"
            text_x = x_end + (8 if v >= 0 else -8)
            anchor = "start" if v >= 0 else "end"
            parts.append(f'<text x="{text_x:.1f}" y="{y+5}" font-size="14" font-family="Arial,sans-serif" text-anchor="{anchor}" fill="#222">{value_label}</text>')
        else:
            parts.append(f'<text x="{zero_x:.1f}" y="{y+5}" font-size="14" font-family="Arial,sans-serif" text-anchor="middle" fill="#777">数据不足</text>')
    parts.append('<text x="450" y="342" font-size="12" font-family="Arial,sans-serif" text-anchor="middle" fill="#555">正值 = 主动买入占优；负值 = 主动卖出占优</text>')
    parts.append("</svg>")
    TAKER_NET_CHART_PATH.parent.mkdir(parents=True, exist_ok=True)
    TAKER_NET_CHART_PATH.write_text("\n".join(parts), encoding="utf-8")

def render_report(summaries: dict[str, Any], derivatives: dict[str, Any],
                 strategy_stats: list[dict[str, Any]] | None = None,
                 run_status: dict[str, Any] | None = None,
                 derivatives_windows: dict[str, dict[str, Any]] | None = None,
                 strategy_market_states: list[dict[str, Any]] | None = None,
                 active_signals: list[dict[str, Any]] | None = None,\n                 indicator_diagnostics: dict[str, dict[str, Any]] | None = None) -> str:
    now = datetime.now(timezone.utc).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M:%S")
    windows = derivatives_windows or {}
    lines = ["# SOL 永续策略研究报告", "", f"> 更新时间：北京时间 {now}", "",
             "## 一、衍生数据变化与市场综述", "",
             "衍生指标优先使用 OKX 历史数据接口按时间窗口对齐；不再以本地15分钟采样点是否命中作为主要数据来源。", "",
             "### 多粒度衍生数据变化", "",
             "| 窗口 | 价格变化 | 持仓量变化 | 资金费率变化 | 当前资金费率 | 主动买卖净量(USDT) | 多空账户比 | 大户账户比 | 大户持仓比 |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    rubik = derivatives.get("rubik", {})
    def metric_text(value, suffix="", precision=2):
        return f"{float(value):+.{precision}f}{suffix}" if value is not None else "接口无数据"
    def ratio_text(value):
        return f"{float(value):.3f}" if value is not None else "接口无数据"
    for tf in TIMEFRAMES:
        row = windows.get(tf, {})
        price_text = metric_text(row.get("price_change_pct"), "%")
        oi_text = metric_text(row.get("oi_usd_change_pct"), "%")
        funding_change = row.get("funding_rate_change_abs")
        funding_change_text = f"{float(funding_change)*10000:+.2f} bps" if funding_change is not None else "暂无历史参考"
        current_funding = (derivatives.get("funding_rate") or [{}])[0].get("fundingRate")
        funding_text = f"{float(current_funding)*100:.4f}%" if current_funding is not None else "接口无数据"
        taker_net = row.get("taker_net_volume")
        taker_text = f"{float(taker_net):+.2f}" if taker_net is not None else "接口无数据"
        lsa = row.get("long_short_accounts_ratio")
        topa = row.get("top_trader_accounts_ratio")
        topp = row.get("top_trader_positions_ratio")
        lines.append(f"| {tf} | {price_text} | {oi_text} | {funding_change_text} | {funding_text} | {taker_text} | {ratio_text(lsa)} | {ratio_text(topa)} | {ratio_text(topp)} |")
    lines += ["", "![各粒度持仓量变化对比](data/report/open_interest_change.svg)", "", "![各粒度主动买卖净量变化对比](data/report/taker_net_volume_change.svg)", ""]
    usable_windows = [row for row in windows.values() if row.get("price_change_pct") is not None and row.get("oi_usd_change_pct") is not None]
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
    lines += ["", "### RSI 与均线最新读数核验", "",
              "以下数值取自最新一根已收盘的15m/30m K线；变化量与上一次成功运行的已保存读数比较。K线时间为该根K线收盘时间（北京时间）。", "",
              "| 周期 | 最新已收盘K线 | RSI14 | 较上次变化 | MA30 | 较上次变化 | EMA10 | 较上次变化 | K线是否推进 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    def indicator_value(value):
        return f"{float(value):.4f}" if isinstance(value, (int, float)) else "数据不足"
    def indicator_delta(value):
        return f"{float(value):+.4f}" if isinstance(value, (int, float)) else "首次记录/无前值"
    for tf in ("15m", "30m"):
        row = (indicator_diagnostics or {}).get(tf, {})
        end_ms = row.get("candle_end_ms")
        candle_time = datetime.fromtimestamp(end_ms / 1000, timezone.utc).astimezone(BEIJING).strftime("%Y-%m-%d %H:%M") if end_ms else "数据不足"
        vals, changes = row.get("values", {}), row.get("changes", {})
        advanced = row.get("candle_advanced")
        advanced_text = "是" if advanced else ("否" if advanced is False else "无法判断")
        lines.append(f"| {tf} | {candle_time} | {indicator_value(vals.get('rsi14'))} | {indicator_delta(changes.get('rsi14'))} | {indicator_value(vals.get('ma30'))} | {indicator_delta(changes.get('ma30'))} | {indicator_value(vals.get('ema10'))} | {indicator_delta(changes.get('ema10'))} | {advanced_text} |")
    lines.append("")
    lines += ["", "### 当前策略信号", ""]

    current_states = strategy_market_states or []
    if current_states:
        lines += ["| 策略 | 周期 | 当前方向/状态 |", "|---|---|---|"]
        for state in current_states:
            lines.append(f"| {state.get('name','—')} | {state.get('timeframe','—')} | {state.get('direction_state','暂无信号')} |")
        lines.append("")
    else:
        lines += ["当前没有已启用策略插件或策略信号。", ""]
    lines += ["", "### 市场简要结论", "",
              f"- **综合倾向：** {market_bias}",
              f"- **价格与持仓关系：** {derivative_summary}",
              f"- **资金费率变化：** {funding_direction}",
              f"- **当前价格：** {_price(latest_price) if latest_price is not None else '暂不可用'}",
              f"- **当前资金费率：** {float(funding_rate)*100:.4f}%" if funding_rate is not None else "- **当前资金费率：** 暂不可用",
              f"- **当前持仓量：** {oi_value if oi_value is not None else '暂不可用'}",
              "- **数据覆盖说明：** 价格使用历史5分钟K线；持仓量、主动买卖净量、多空账户比、大户账户多空比及大户持仓多空比均已接入OKX Rubik历史接口。资金费率变化使用本地采样比较，5m/15m/2H窗口可能因历史采样时间不匹配而显示暂无历史参考。", "",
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
            lines.append(f"| {sig.get('name',sig.get('strategy_id','—'))} | {sig.get('timeframe','—')} | {sig.get('direction','—')} | {role} | {sig.get('status_label',status_labels.get(sig.get('status',''),sig.get('status','—')))} | {signal_time} | {_price(entry)} | {_price(sig.get('take_profit'))} | {_price(sig.get('stop_loss'))} | {deadline_text} |")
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
    windows = kwargs.get("derivatives_windows") or (args[4] if len(args) > 4 else {}) or {}
    _write_open_interest_chart(windows)
    _write_taker_net_chart(windows)
    return content
