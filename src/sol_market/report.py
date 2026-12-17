"""Deterministic multi-timeframe SOL report renderer and Supabase report writer."""
from __future__ import annotations

import html
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

from sol_market.analysis import analyze_candles
from sol_market.providers.qwenpaw import load_bundle, build_market_payload
from sol_market.strategies.rsi_trend import detect_rsi_signals
from sol_market.supabase import SupabaseRest

UTC8 = timezone(timedelta(hours=8))
TIMEFRAMES = ("5m", "15m", "30m", "1h", "2h", "4h")
OI_WINDOWS = ("15m", "30m", "1h", "2h", "4h", "8h")
FLOW_WINDOWS = ("15m", "1h", "4h", "8h")
STRUCTURE_WINDOWS = ("15m", "30m", "1h", "2h", "4h", "8h")


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _fmt(value: Any, digits: int = 2, suffix: str = "") -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value):,.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return "—"


def _trend(item: dict | None) -> str:
    if not item:
        return "数据不足"
    close, ema21, ema55 = item.get("close"), item.get("ema21"), item.get("ema55")
    if ema21 is None or ema55 is None:
        return "偏多" if close is not None and ema21 is not None and close > ema21 else "偏空/震荡"
    if close > ema21 > ema55:
        return "多头排列"
    if close < ema21 < ema55:
        return "空头排列"
    return "震荡/分化"


def _svg_chart(candles: list[dict], rsi_values: list[float | None], oi_rows: list[dict], out: Path) -> None:
    rows = candles[-96:]
    width, height = 1000, 620
    left, right = 70, 960
    price_top, price_bottom = 45, 290
    rsi_top, rsi_bottom = 350, 485
    oi_top, oi_bottom = 535, 590
    closes = [float(x["close"]) for x in rows]
    low, high = min(closes), max(closes)
    if high == low:
        high += 1
    def points(values, top, bottom, vmin, vmax):
        if vmax == vmin:
            vmax += 1
        result = []
        n = max(1, len(values) - 1)
        for i, value in enumerate(values):
            if value is None:
                continue
            x = left + (right-left) * i / n
            y = bottom - (float(value)-vmin) / (vmax-vmin) * (bottom-top)
            result.append(f"{x:.1f},{y:.1f}")
        return " ".join(result)
    price_points = points(closes, price_top, price_bottom, low, high)
    rsi_slice = rsi_values[-len(rows):]
    rsi_points = points(rsi_slice, rsi_top, rsi_bottom, 0, 100)
    oi_history = [float(x.get("sumOpenInterestValue", 0)) for x in oi_rows[-len(rows):]]
    oi_points = points(oi_history, oi_top, oi_bottom, min(oi_history or [0]), max(oi_history or [1]))
    latest = closes[-1]
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="#ffffff"/>
<text x="70" y="25" font-size="18" font-weight="bold" fill="#222">SOLUSDT · 15m close (last {len(rows)} closed candles)</text>
<text x="960" y="25" text-anchor="end" font-size="16" fill="#222">Last: {latest:.2f}</text>
<line x1="70" y1="290" x2="960" y2="290" stroke="#aaa"/><line x1="70" y1="45" x2="960" y2="45" stroke="#ddd"/>
<polyline points="{price_points}" fill="none" stroke="#1769aa" stroke-width="2.5"/>
<text x="70" y="330" font-size="16" fill="#222">RSI(14)</text>
<line x1="70" y1="{rsi_bottom-(50/100)*(rsi_bottom-rsi_top):.1f}" x2="960" y2="{rsi_bottom-(50/100)*(rsi_bottom-rsi_top):.1f}" stroke="#aaa" stroke-dasharray="5,5"/>
<polyline points="{rsi_points}" fill="none" stroke="#8a4fbf" stroke-width="2"/>
<text x="70" y="515" font-size="16" fill="#222">Open Interest · USD value (5m history)</text>
<polyline points="{oi_points}" fill="none" stroke="#d17a00" stroke-width="2"/>
<text x="70" y="610" font-size="12" fill="#666">Source: QwenPaw / Binance USD-M Futures · only fully closed candles included</text>
</svg>'''
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(svg, encoding="utf-8")



def _candidate_levels(candles: list[dict], current_price: float, lookback: int) -> dict:
    """Find nearest confirmed local swing levels; return no level rather than inventing one."""
    rows = candles[-lookback:]
    swing_highs: list[float] = []
    swing_lows: list[float] = []
    for i in range(2, len(rows) - 2):
        high = float(rows[i]["high"])
        low = float(rows[i]["low"])
        left_right_highs = [float(rows[j]["high"]) for j in (i - 2, i - 1, i + 1, i + 2)]
        left_right_lows = [float(rows[j]["low"]) for j in (i - 2, i - 1, i + 1, i + 2)]
        if high >= max(left_right_highs) and high > current_price:
            swing_highs.append(high)
        if low <= min(left_right_lows) and low < current_price:
            swing_lows.append(low)
    resistances = sorted(set(swing_highs))
    supports = sorted(set(swing_lows), reverse=True)
    return {
        "support": supports[0] if supports else None,
        "resistance": resistances[0] if resistances else None,
        "support_candidates": supports[:2],
        "resistance_candidates": resistances[:2],
        "method": "nearest confirmed 2-left/2-right local swing within lookback",
        "bars_used": len(rows),
    }


def _build_report(settings, task_slot: str, ingestion_result: dict, bundle: dict) -> tuple[str, dict, dict, list[dict]]:
    manifest = bundle["manifest"]
    raw = bundle["files"]
    payload = build_market_payload(bundle, settings.symbol)
    now = datetime.now(timezone.utc)
    collected_at = _dt(manifest["collected_at"])
    age_minutes = max(0.0, (now - collected_at).total_seconds() / 60.0)
    clock_skew = (collected_at - now).total_seconds() > 300
    fresh = age_minutes <= 30 and not clock_skew

    candle_map = payload["candles"]
    candle_rows = {
        tf: sorted(candle_map[tf], key=lambda x: x["close_time"])
        for tf in TIMEFRAMES
    }
    features = {tf: analyze_candles(candle_rows[tf]) for tf in TIMEFRAMES}
    latest_price = float(features["5m"]["close"])
    five_min = candle_rows["5m"]
    price_change_24h = (
        (latest_price / float(five_min[-289]["close"]) - 1) * 100
        if len(five_min) >= 289 else None
    )
    change_24h_text = f"{price_change_24h:+.2f}%" if price_change_24h is not None else "历史不足"

    oi = {x["interval"]: x for x in payload["open_interest"]}
    flow = {x["interval"]: x for x in payload["taker_flow"]}
    structures = {
        (x["structure_type"], x["interval"]): x
        for x in payload["market_structure"]
    }
    funding = payload["funding"][0] if payload["funding"] else {}
    premium = raw["mark_premium_funding.json"]["data"]["premium_index"]
    orderbook = raw["orderbook.json"]["data"]
    bids, asks = orderbook.get("bids", []), orderbook.get("asks", [])
    best_bid = float(bids[0][0]) if bids else None
    best_ask = float(asks[0][0]) if asks else None
    spread = best_ask - best_bid if best_bid is not None and best_ask is not None else None
    midpoint = (best_ask + best_bid) / 2 if best_ask is not None and best_bid is not None else None
    spread_bps = spread / midpoint * 10000 if spread is not None and midpoint else None
    bid_depth = sum(float(p) * float(q) for p, q in bids[:20])
    ask_depth = sum(float(p) * float(q) for p, q in asks[:20])
    depth_imbalance = (
        (bid_depth - ask_depth) / (bid_depth + ask_depth)
        if bid_depth + ask_depth else None
    )

    raw_signals = []
    if fresh:
        for timeframe in ("15m", "30m"):
            raw_signals.extend(detect_rsi_signals(candle_rows[timeframe], timeframe))
    signals = []
    for signal in raw_signals:
        signals.append({
            **signal,
            "entry_reference": round(float(signal["entry_reference"]), 2),
            "take_profit": round(float(signal["take_profit"]), 2),
            "stop_loss": round(float(signal["stop_loss"]), 2),
            "risk_reward_ratio": round(1.2 / 2.5, 3),
            "order_type": "LIMIT",
        })

    trend_1h, trend_4h = _trend(features["1h"]), _trend(features["4h"])
    if "多头" in trend_1h and "多头" in trend_4h:
        bias = "偏多"
    elif "空头" in trend_1h and "空头" in trend_4h:
        bias = "偏空"
    else:
        bias = "震荡/周期分歧"

    if not fresh:
        decision_status = "BLOCKED_STALE_DATA"
        decision_text = f"暂停新开仓：快照已过期（约{age_minutes:.0f}分钟），等待新快照。"
    elif signals:
        decision_status = "SIGNAL"
        decision_text = f"检测到{len(signals)}条RSI规则触发；按限价参考入场价、止盈和止损分别评估。"
    else:
        decision_status = "NO_NEW_SIGNAL"
        decision_text = "当前15m/30m RSI(14)未出现新的规则触发；不追价，不强制生成交易指令。"

    rsi15, rsi30 = features["15m"].get("rsi14"), features["30m"].get("rsi14")
    market_summary = (
        f"SOLUSDT最新已收盘5m价格为{latest_price:.2f}，24h涨跌{change_24h_text}；"
        f"1h结构为{trend_1h}，4h结构为{trend_4h}，综合方向偏向{bias}。"
        f"15m/30m RSI(14)分别为{_fmt(rsi15, 1)} / {_fmt(rsi30, 1)}。"
    )

    # The requested 4h and 8h levels are reference zones, not price forecasts.
    # 4h horizon: last 16 closed 15m candles; 8h horizon: last 8 closed 1h candles.
    level_4h = _candidate_levels(candle_rows["15m"], latest_price, 16)
    level_8h = _candidate_levels(candle_rows["1h"], latest_price, 8)
    key_levels = {
        "first_support_4h": level_4h["support"],
        "first_resistance_4h": level_4h["resistance"],
        "second_support_8h": level_8h["support"],
        "second_resistance_8h": level_8h["resistance"],
        "method": {
            "4h": "15m最近16根已收盘K线中的最近确认局部摆动点",
            "8h": "1h最近8根已收盘K线中的最近确认局部摆动点",
            "pivot": "左右各2根K线确认；无有效摆动点时显示缺失，不用区间极值冒充支撑阻力",
        },
        "detail": {"4h": level_4h, "8h": level_8h},
    }

    # Market-structure source contract currently contains Top Trader aggregates only.
    # Do not relabel them as all-market account ratios.
    structure_lines = []
    for tf in STRUCTURE_WINDOWS:
        acct = structures.get(("account_ratio", tf), {})
        pos = structures.get(("position_ratio", tf), {})
        structure_lines.append(
            f"| {tf} | {_fmt(acct.get('long_ratio') * 100 if acct.get('long_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(acct.get('short_ratio') * 100 if acct.get('short_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(acct.get('long_short_ratio'), 3)} ({_fmt((acct.get('metadata') or {}).get('long_short_ratio_change'), 3)}) | "
            f"{_fmt(pos.get('long_ratio') * 100 if pos.get('long_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(pos.get('short_ratio') * 100 if pos.get('short_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(pos.get('long_short_ratio'), 3)} ({_fmt((pos.get('metadata') or {}).get('long_short_ratio_change'), 3)}) |"
        )

    oi_lines = []
    for tf in OI_WINDOWS:
        row = oi.get(tf, {})
        oi_lines.append(
            f"| {tf} | {_fmt(row.get('oi_usd'), 0)} | {_fmt(row.get('oi_contracts'), 2)} | "
            f"{_fmt(row.get('oi_change'), 2)} | {_fmt(row.get('oi_change_pct'), 2, '%')} |"
        )

    flow_lines = []
    for tf in FLOW_WINDOWS:
        row = flow.get(tf, {})
        flow_lines.append(
            f"| {tf} | {_fmt(row.get('taker_buy_volume'), 2)} | {_fmt(row.get('taker_sell_volume'), 2)} | "
            f"{_fmt(row.get('volume_delta'), 2)} | {_fmt(row.get('metadata', {}).get('buy_sell_ratio'), 3)} |"
        )

    timeframe_lines = []
    for tf in TIMEFRAMES:
        f = features[tf]
        timeframe_lines.append(
            f"| {tf} | {f['close']:.2f} | {_fmt(f.get('ma20'))} | {_fmt(f.get('ma60'))} | "
            f"{_fmt(f.get('ema21'))} | {_fmt(f.get('ema55'))} | {_fmt(f.get('rsi14'), 1)} | "
            f"{_fmt(f.get('macd_histogram'), 4)} | {_trend(f)} | {f['closed_candle_count']} |"
        )

    signal_lines = []
    for signal in signals:
        signal_lines.append(
            f"| {signal['timeframe']} | {signal['order_type']} | {signal['direction']} | {signal['rsi_threshold']:.0f} | "
            f"{signal['entry_reference']:.2f} | {signal['take_profit']:.2f} | {signal['stop_loss']:.2f} | "
            f"{signal['risk_reward_ratio']:.3f} | {signal['entry_expires_at']} | {signal['triggered_at']} |"
        )
    if not signal_lines:
        signal_lines = ["| — | — | 暂无新触发 | — | — | — | — | — | — | — |"]

    next_funding = funding.get("next_funding_time")
    next_funding_display = (
        _dt(next_funding).astimezone(UTC8).strftime("%Y-%m-%d %H:%M:%S UTC+8")
        if next_funding else "—"
    )
    funding_rate = funding.get("funding_rate")
    funding_rate_pct = float(funding_rate) * 100 if funding_rate is not None else None
    report_time = now.astimezone(UTC8).strftime("%Y-%m-%d %H:%M:%S UTC+8")
    collected_local = collected_at.astimezone(UTC8).strftime("%Y-%m-%d %H:%M:%S UTC+8")
    freshness_label = "新鲜" if fresh else "过期/时钟异常"
    datasets = manifest.get("datasets", {})
    all_datasets_ok = all(x.get("status") == "ok" for x in datasets.values()) and len(datasets) == 7
    market_run = next(
        (x for x in ingestion_result.get("ingestions", []) if x.get("source") == "binance_qwenpaw"),
        {},
    )
    whale_run = next(
        (x for x in ingestion_result.get("ingestions", []) if x.get("source") in {"whale_gateway", "traderspy"}),
        None,
    )
    quality = {
        "manifest_status": manifest.get("status"),
        "snapshot_collected_at": manifest.get("collected_at"),
        "snapshot_age_minutes": round(age_minutes, 2),
        "freshness": freshness_label,
        "closed_candles": {tf: len(candle_rows[tf]) for tf in TIMEFRAMES},
        "all_seven_datasets_ok": all_datasets_ok,
        "open_candles_excluded": True,
        "liquidation_data_available": False,
        "whale_account_data_available": bool(whale_run),
        "whale_scan_included_in_this_run": bool(whale_run),
        "all_market_account_ratio_available": False,
        "top_trader_account_and_position_ratios_available": bool(structures),
    }
    trade_decision = {
        "status": decision_status,
        "directional_bias": bias,
        "signals": signals,
        "entry_method": "LIMIT_ORDER_AT_TRIGGER_CANDLE_MIDPOINT",
        "order_type": "LIMIT",
        "take_profit_pct": 1.2,
        "stop_loss_pct": 2.5,
        "risk_reward_ratio": round(1.2 / 2.5, 3),
        "entry_validity_hours": 1,
        "outcome_validity_hours": 4,
        "historical_probability": None,
        "probability_note": "不改动原有概率统计机制；当前报告未取得可验证的历史信号结果统计值，不显示虚构胜率。",
    }
    structure_json = {
        "timeframes": features,
        "derivatives": {
            "open_interest": payload["open_interest"],
            "taker_flow": payload["taker_flow"],
            "top_trader_ratios": payload["market_structure"],
            "all_market_account_ratio": None,
        },
        "orderbook": {
            "best_bid": best_bid, "best_ask": best_ask, "spread": spread,
            "spread_bps": spread_bps, "bid_depth_top20_usd": bid_depth,
            "ask_depth_top20_usd": ask_depth, "depth_imbalance": depth_imbalance,
        },
        "funding": funding,
    }

    whale_text = (
        f"本次运行包含巨鲸数据接入（{whale_run.get('records_received', '—')}条合格持仓记录）；"
        "逐账户明细与成交记录仍以数据源实际返回内容为准。"
        if whale_run else
        "本次报告任务没有执行TraderSpy个体巨鲸扫描，因此当前报告不提供巨鲸地址、方向、名义价值、杠杆、未实现盈亏及周期内实际成交明细。"
    )
    report = f'''# SOLUSDT 永续合约综合市场报告

> 报告时间：{report_time}  
> 数据来源：QwenPaw → Binance USDⓈ-M Futures → GitHub Actions → Supabase  
> 快照采集：{collected_local} · 数据状态：**{freshness_label}** · 本报告不自动下单

## 1. 市场综合判断

{market_summary}

- **综合方向：** {bias}
- **1h结构：** {trend_1h}；**4h结构：** {trend_4h}
- **15m / 30m RSI(14)：** {_fmt(rsi15, 1)} / {_fmt(rsi30, 1)}
- **交易状态：** {decision_text}

![SOL 多周期市场图](reports/sol_market_dashboard.svg)

### 多周期技术结构

| 周期 | 收盘价 | MA20 | MA60 | EMA21 | EMA55 | RSI14 | MACD柱 | 结构 | 已收盘K线 |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
{chr(10).join(timeframe_lines)}

## 2. 市场变化

### 2.1 OI变化（Binance SOLUSDT永续）

| 周期 | OI名义价值(USD) | OI合约数量(SOL) | OI变化(SOL) | OI变化率 |
|---|---:|---:|---:|---:|
{chr(10).join(oi_lines)}

### 2.2 主动买卖与窗口CVD增量（Binance）

| 周期 | 主动买入量(SOL) | 主动卖出量(SOL) | 主动买卖量差 / CVD增量(SOL) | 买卖量比 |
|---|---:|---:|---:|---:|
{chr(10).join(flow_lines)}

说明：CVD增量按所列窗口内主动买入量减主动卖出量计算；它是窗口净主动成交量，不代表从历史起点累计的绝对CVD值。

### 2.3 订单簿与资金费率

| 指标 | 当前值 |
|---|---:|
| 最优买价 | {_fmt(best_bid)} |
| 最优卖价 | {_fmt(best_ask)} |
| 买卖价差 | {_fmt(spread, 4)}（{_fmt(spread_bps, 2)} bps） |
| 买盘前20档名义深度 | {_fmt(bid_depth, 0)} USD |
| 卖盘前20档名义深度 | {_fmt(ask_depth, 0)} USD |
| 深度不平衡（正值偏买） | {_fmt(depth_imbalance, 4)} |
| 当前资金费率 | {_fmt(funding_rate_pct, 6, '%')} |
| 下次资金费结算 | {next_funding_display} |

## 3. 市场结构

### Binance全市场账户多空比

**当前数据未接入。** 现有快照只包含Top Trader账户与持仓比例，不能用Top Trader数据代替全市场账户数据。

### Binance Top Trader账户与持仓多空比

| 周期 | 多头账户占比 | 空头账户占比 | 账户多空比（变化） | 多头持仓占比 | 空头持仓占比 | 持仓多空比（变化） |
|---|---:|---:|---:|---:|---:|---:|
{chr(10).join(structure_lines)}

## 4. 巨鲸持仓监测

筛选标准：单个SOL永续仓位名义价值严格大于500,000 USDT，多空分开统计；覆盖Binance、Hyperliquid、Bybit、OKX。

| 交易所 | Wallet地址/账户标识 | 方向 | 名义价值(USD) | 杠杆 | 未实现盈亏(USD) | 周期内仓位变化 | 实际成交明细 |
|---|---|---|---:|---:|---:|---|---|
| — | — | — | — | — | — | {whale_text} | 当前报告未取得逐账户成交记录 |

本次未执行TraderSpy巨鲸扫描时，上表保持缺失状态；不会用Top Trader聚合比例替代个体巨鲸地址或实际成交明细。

## 5. 关键价格区域

| 观察窗口 | 支撑区域 | 阻力区域 | 计算口径 |
|---|---:|---:|---|
| 第一组：未来4h观察 | {_fmt(level_4h['support'])} | {_fmt(level_4h['resistance'])} | 最近16根已收盘15m K线中的最近确认摆动点 |
| 第二组：未来8h观察 | {_fmt(level_8h['support'])} | {_fmt(level_8h['resistance'])} | 最近8根已收盘1h K线中的最近确认摆动点 |

说明：以上是基于已收盘K线识别的候选结构位，不是价格预测或保证触及的目标位。算法要求左右各2根K线确认局部高低点；没有有效候选时显示“—”，不以简单区间极值冒充支撑/阻力。

## 6. 历史概率统计

本模块保留原有GitHub概率统计机制，不在本次报告程序修正中改动其计算或数据流程。当前报告没有取得可验证的信号生命周期与结果统计值，因此不展示胜率或预测概率；不会用技术指标分数替代真实历史统计。

## 7. 正式交易指令（RSI趋势策略）

规则保持不变：RSI(14)上穿50/70触发独立多头信号；下穿50/30触发独立空头信号。限价参考入场价为触发K线中点；止盈1.2%，止损2.5%；挂单有效1小时，成交后观察止盈止损4小时。

| 周期 | 委托类型 | 方向 | RSI阈值 | 限价入场 | 止盈价 | 止损价 | 盈亏比(R/R) | 挂单有效期 | 触发时间 |
|---|---|---|---:|---:|---:|---:|---:|---|---|
{chr(10).join(signal_lines)}

{ "⚠️ 当前快照已过期或时钟异常，所有新开仓指令均被阻断。" if not fresh else "未触发信号时保持观望，不强制生成交易指令。" }

## 8. 数据质量审计

| 审计项目 | 状态 / 结果 |
|---|---|
| 交易标的 | {manifest.get("symbol")} |
| QwenPaw manifest | {manifest.get("status")} |
| 七类数据集 | {"全部通过" if all_datasets_ok else "存在异常"} |
| 快照采集时间 | {collected_local} |
| 快照年龄 | {age_minutes:.1f} 分钟 |
| 数据新鲜度 | {freshness_label}（新开仓信号要求不超过30分钟） |
| 未收盘K线 | 已过滤 |
| OI窗口 | 15m / 30m / 1h / 2h / 4h / 8h |
| 主动买卖窗口 | 15m / 1h / 4h / 8h |
| 全市场账户多空比 | 未接入 |
| Top Trader账户/持仓比例 | 已接入 |
| 个体巨鲸扫描 | {"本次任务已执行" if whale_run else "本次任务未执行"} |
| 爆仓数据 | 当前快照未提供 |
| Supabase本次市场入库 | {market_run.get("records_saved", 0)} 条 |
| 任务编号 | {task_slot} |

---
*自动生成；所有价格保留两位小数。缺失数据明确标记，不以其他指标代替；过期数据不生成新开仓指令。*
'''
    return report, quality, {
        "market_summary": market_summary,
        "whale_summary": whale_text,
        "market_structure": structure_json,
        "key_levels": key_levels,
        "trade_decision": trade_decision,
    }, signals


def generate_market_report(settings, task_slot: str, ingestion_result: dict) -> dict:
    bundle = load_bundle(settings.snapshot_dir)
    markdown, quality, payload, signals = _build_report(settings, task_slot, ingestion_result, bundle)
    root = Path(__file__).resolve().parents[2]
    (root / "README.md").write_text(markdown, encoding="utf-8")
    market_payload = build_market_payload(bundle, settings.symbol)
    candle_rows = market_payload["candles"]["15m"]
    from sol_market.indicators import rsi
    closes = [float(x["close"]) for x in candle_rows]
    oi_history = bundle["files"]["open_interest.json"]["data"]["history_5m"]
    _svg_chart(candle_rows, rsi(closes, 14), oi_history, root / "reports" / "sol_market_dashboard.svg")

    db = SupabaseRest(settings.supabase_url, settings.supabase_service_role_key)
    market_run = next(
        (x for x in ingestion_result.get("ingestions", []) if x.get("source") == "binance_qwenpaw"),
        {},
    )
    row = {
        "ingestion_run_id": market_run.get("run_id"),
        "report_time": datetime.now(timezone.utc).isoformat(),
        "symbol": settings.symbol,
        "market_summary": payload["market_summary"],
        "whale_summary": payload["whale_summary"],
        "market_structure": payload["market_structure"],
        "key_levels": payload["key_levels"],
        "trade_decision": payload["trade_decision"],
        "data_quality": quality,
        "source_snapshot": {
            "provider": "QwenPaw",
            "manifest": bundle["manifest"],
            "snapshot_directory": "data/binance/latest",
            "task_slot": task_slot,
        },
    }
    saved = db.insert("market_reports", [row])
    return {
        "report_saved": bool(saved),
        "report_id": saved[0].get("id") if saved else None,
        "signals_generated": len(signals),
        "data_freshness": quality["freshness"],
        "snapshot_age_minutes": quality["snapshot_age_minutes"],
        "readme": "README.md",
        "chart": "reports/sol_market_dashboard.svg",
    }
