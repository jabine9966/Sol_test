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
WINDOWS = ("5m", "15m", "30m", "1h", "2h", "4h", "8h")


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


def _build_report(settings, task_slot: str, ingestion_result: dict, bundle: dict) -> tuple[str, dict, dict, list[dict]]:
    manifest = bundle["manifest"]
    payload = build_market_payload(bundle, settings.symbol)
    raw = bundle["files"]
    now = datetime.now(timezone.utc)
    collected_at = _dt(manifest["collected_at"])
    age_minutes = max(0.0, (now - collected_at).total_seconds() / 60.0)
    clock_skew = (collected_at - now).total_seconds() > 300
    fresh = age_minutes <= 30 and not clock_skew

    candle_map = payload["candles"]
    features = {}
    candle_rows = {}
    for timeframe in TIMEFRAMES:
        candle_rows[timeframe] = sorted(candle_map[timeframe], key=lambda x: x["close_time"])
        features[timeframe] = analyze_candles(candle_rows[timeframe])

    latest_price = float(features["5m"]["close"])
    price_change_24h = None
    five_min = candle_rows["5m"]
    if len(five_min) >= 289:
        price_change_24h = (latest_price / float(five_min[-289]["close"]) - 1) * 100
    change_24h_text = f"{price_change_24h:+.2f}%" if price_change_24h is not None else "历史不足"

    oi = {x["interval"]: x for x in payload["open_interest"]}
    flow = {x["interval"]: x for x in payload["taker_flow"]}
    structures = {(x["structure_type"], x["interval"]): x for x in payload["market_structure"]}
    funding = payload["funding"][0] if payload["funding"] else {}
    premium = raw["mark_premium_funding.json"]["data"]["premium_index"]
    orderbook = raw["orderbook.json"]["data"]
    bids = orderbook.get("bids", [])
    asks = orderbook.get("asks", [])
    best_bid = float(bids[0][0]) if bids else None
    best_ask = float(asks[0][0]) if asks else None
    spread = (best_ask - best_bid) if best_ask is not None and best_bid is not None else None
    spread_bps = (spread / ((best_ask + best_bid) / 2) * 10000) if spread is not None and (best_ask + best_bid) else None
    bid_depth = sum(float(p) * float(q) for p, q in bids[:20])
    ask_depth = sum(float(p) * float(q) for p, q in asks[:20])
    depth_imbalance = (bid_depth - ask_depth) / (bid_depth + ask_depth) if bid_depth + ask_depth else None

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
        })

    trend_1h = _trend(features.get("1h"))
    trend_4h = _trend(features.get("4h"))
    if "多头" in trend_1h and "多头" in trend_4h:
        bias = "偏多"
    elif "空头" in trend_1h and "空头" in trend_4h:
        bias = "偏空"
    else:
        bias = "震荡/周期分歧"

    if not fresh:
        decision_status = "BLOCKED_STALE_DATA"
        decision_text = f"暂停新开仓：快照已过期（约{age_minutes:.0f}分钟），等待QwenPaw新快照。"
    elif signals:
        decision_status = "SIGNAL"
        decision_text = f"检测到{len(signals)}条RSI趋势策略触发信号；按每条信号独立的入场、止盈和止损参数评估。"
    else:
        decision_status = "NO_NEW_SIGNAL"
        decision_text = "当前15m/30m RSI(14)未出现新的规则触发；不追价，不生成强制入场指令。"

    rsi15 = features["15m"].get("rsi14")
    rsi30 = features["30m"].get("rsi14")
    oi8 = oi.get("8h", {})
    cvd8 = flow.get("8h", {})
    account8 = structures.get(("account_ratio", "8h"), {})
    position8 = structures.get(("position_ratio", "8h"), {})
    market_summary = (
        f"SOLUSDT最新已收盘5m价格为{latest_price:.2f}，24h涨跌{change_24h_text}；1h结构为{trend_1h}，4h结构为{trend_4h}，"
        f"综合方向偏向{bias}。15m/30m RSI分别为{_fmt(rsi15,1)} / {_fmt(rsi30,1)}。"
        f"8h OI变化{_fmt(oi8.get('oi_change_pct'),2,'%')}，8h主动买卖量差{_fmt(cvd8.get('volume_delta'),2)} SOL。"
    )
    whale_summary = "本报告不把Binance Top Trader账户/持仓比例误称为单个巨鲸账户；个体巨鲸监测需单独运行TraderSpy数据接入。"

    timeframe_lines = []
    for tf in TIMEFRAMES:
        f = features[tf]
        timeframe_lines.append(
            f"| {tf} | {f['close']:.2f} | {_fmt(f.get('ma20'))} | {_fmt(f.get('ma60'))} | "
            f"{_fmt(f.get('ema21'))} | {_fmt(f.get('ema55'))} | {_fmt(f.get('rsi14'),1)} | "
            f"{_fmt(f.get('macd_histogram'),4)} | { _trend(f) } | {f['closed_candle_count']} |"
        )

    deriv_lines = []
    for tf in WINDOWS:
        oi_row, flow_row = oi[tf], flow[tf]
        acct = structures[("account_ratio", tf)]
        pos = structures[("position_ratio", tf)]
        deriv_lines.append(
            f"| {tf} | {_fmt(oi_row.get('oi_usd'),0)} | {_fmt(oi_row.get('oi_change_pct'),2,'%')} | "
            f"{_fmt(flow_row.get('volume_delta'),1)} | {_fmt(acct.get('long_short_ratio'),3)} "
            f"({_fmt((acct.get('metadata') or {}).get('long_short_ratio_change'),3)}) | "
            f"{_fmt(pos.get('long_short_ratio'),3)} ({_fmt((pos.get('metadata') or {}).get('long_short_ratio_change'),3)}) |"
        )

    signal_lines = []
    for signal in signals:
        signal_lines.append(
            f"| {signal['timeframe']} | {signal['direction']} | {signal['rsi_threshold']:.0f} | "
            f"{signal['entry_reference']:.2f} | {signal['take_profit']:.2f} | {signal['stop_loss']:.2f} | "
            f"{signal['triggered_at']} |"
        )
    if not signal_lines:
        signal_lines = ["| — | 暂无新触发 | — | — | — | — | — |"]

    next_funding = funding.get("next_funding_time")
    next_funding_display = _dt(next_funding).astimezone(UTC8).strftime("%Y-%m-%d %H:%M:%S UTC+8") if next_funding else "—"
    funding_rate = funding.get("funding_rate")
    funding_rate_pct = float(funding_rate) * 100 if funding_rate is not None else None
    report_time = now.astimezone(UTC8).strftime("%Y-%m-%d %H:%M:%S UTC+8")
    collected_local = collected_at.astimezone(UTC8).strftime("%Y-%m-%d %H:%M:%S UTC+8")
    freshness_label = "新鲜" if fresh else "过期/时钟异常"
    quality = {
        "manifest_status": manifest.get("status"),
        "snapshot_collected_at": manifest.get("collected_at"),
        "snapshot_age_minutes": round(age_minutes, 2),
        "freshness": freshness_label,
        "closed_candles": {tf: len(candle_rows[tf]) for tf in TIMEFRAMES},
        "all_seven_datasets_ok": all(x.get("status") == "ok" for x in manifest.get("datasets", {}).values()),
        "open_candles_excluded": True,
        "liquidation_data_available": False,
        "whale_account_data_available": False,
    }
    trade_decision = {
        "status": decision_status, "directional_bias": bias,
        "signals": signals, "entry_method": "immediate at trigger candle midpoint",
        "take_profit_pct": 1.2, "stop_loss_pct": 2.5,
        "entry_validity_hours": 1, "outcome_validity_hours": 4,
        "historical_probability": None,
        "probability_note": "未发现可用的信号生命周期/结果统计表或历史胜率记录；不生成虚构概率。",
    }
    structure_json = {
        "timeframes": features,
        "derivatives": {"open_interest": payload["open_interest"], "taker_flow": payload["taker_flow"], "top_trader_ratios": payload["market_structure"]},
        "orderbook": {"best_bid": best_bid, "best_ask": best_ask, "spread": spread, "spread_bps": spread_bps, "bid_depth_top20_usd": bid_depth, "ask_depth_top20_usd": ask_depth, "depth_imbalance": depth_imbalance},
        "funding": funding,
    }
    key_levels = {}
    for tf in ("15m", "30m", "1h", "4h"):
        recent = candle_rows[tf][-24:]
        key_levels[tf] = {"recent_high": max(float(x["high"]) for x in recent), "recent_low": min(float(x["low"]) for x in recent)}
    report = f'''# SOLUSDT 永续合约综合市场报告

> 最近一次完整报告 · {report_time}  
> 数据来源：QwenPaw → Binance USDⓈ-M Futures → GitHub Actions → Supabase  
> 快照采集：{collected_local} · 数据状态：**{freshness_label}** · 交易执行：模拟分析，不自动下单

## 市场方向与核心判断

{market_summary}

- **短中周期方向：** {bias}
- **数据新鲜度：** {freshness_label}（约 {age_minutes:.0f} 分钟前采集）
- **交易决策：** {decision_text}

![SOL 多周期市场图](reports/sol_market_dashboard.svg)

## 多周期技术结构

| 周期 | 收盘价 | MA20 | MA60 | EMA21 | EMA55 | RSI14 | MACD柱 | 结构 | 已收盘K线 |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
{chr(10).join(timeframe_lines)}

## 衍生品资金行为（Binance）

| 窗口 | OI名义价值(USD) | OI变化 | 主动买卖量差(SOL) | Top Trader账户多空比（变化） | Top Trader持仓多空比（变化） |
|---|---:|---:|---:|---:|---:|
{chr(10).join(deriv_lines)}

说明：OI变化与主动买卖量差由QwenPaw保存的5分钟历史序列聚合；Top Trader两列分别是账户比例和持仓比例，不代表独立巨鲸账户。

## 订单簿与资金费率

| 指标 | 当前值 |
|---|---:|
| 最优买价 | {_fmt(best_bid)} |
| 最优卖价 | {_fmt(best_ask)} |
| 买卖价差 | {_fmt(spread,4)}（{_fmt(spread_bps,2)} bps） |
| 买盘前20档名义深度 | {_fmt(bid_depth,0)} USD |
| 卖盘前20档名义深度 | {_fmt(ask_depth,0)} USD |
| 深度不平衡（正值偏买） | {_fmt(depth_imbalance,4)} |
| 当前资金费率 | {_fmt(funding_rate_pct,6,'%')} |
| 下次资金费结算 | {next_funding_display} |

## 交易指令（RSI趋势策略）

策略规则：RSI(14)上穿50/70触发独立多头信号；下穿50/30触发独立空头信号。参考入场价为触发K线中点；止盈1.2%，止损2.5%；入场信号有效1小时，入场后止盈止损观察4小时。

| 周期 | 方向 | RSI阈值 | 参考入场价 | 止盈价 | 止损价 | 触发时间 |
|---|---|---:|---:|---:|---:|---|
{chr(10).join(signal_lines)}

{ "⚠️ 当前快照已过期，所有新开仓信号均被阻断。" if not fresh else "未触发的周期不会强制生成交易指令。" }

## 历史信号概率与胜率

当前仓库和Supabase表结构中未发现已落地的信号生命周期/结果统计记录，因此**本报告不显示胜率或预测概率数字**。这部分不能用技术指标分数替代真实历史统计，也没有改动既有概率统计规则。

## 巨鲸监测

{whale_summary}

## 数据质量与运行状态

| 项目 | 状态 |
|---|---|
| QwenPaw manifest | {manifest.get("status")} |
| 七类数据集 | {"全部通过" if quality["all_seven_datasets_ok"] else "存在异常"} |
| 快照采集时间 | {collected_local} |
| 快照年龄 | {age_minutes:.1f} 分钟 |
| 未收盘K线 | 已过滤 |
| 爆仓数据 | 当前采集器未提供，未推断 |
| 单账户巨鲸 | 需独立TraderSpy数据源 |
| Supabase入库 | {ingestion_result.get("ingestions", [{}])[0].get("records_saved", 0)} 条记录 |
| 任务编号 | {task_slot} |

---
*自动生成报告；所有价格保留两位小数。数据不足、过期或缺失时不推断交易方向。*
'''
    return report, quality, {"market_summary": market_summary, "whale_summary": whale_summary, "market_structure": structure_json, "key_levels": key_levels, "trade_decision": trade_decision}, signals


def generate_market_report(settings, task_slot: str, ingestion_result: dict) -> dict:
    bundle = load_bundle(settings.snapshot_dir)
    markdown, quality, payload, signals = _build_report(settings, task_slot, ingestion_result, bundle)
    root = Path(__file__).resolve().parents[2]
    (root / "README.md").write_text(markdown, encoding="utf-8")
    candle_rows = build_market_payload(bundle, settings.symbol)["candles"]["15m"]
    from sol_market.indicators import rsi
    closes = [float(x["close"]) for x in candle_rows]
    oi_history = bundle["files"]["open_interest.json"]["data"]["history_5m"]
    _svg_chart(candle_rows, rsi(closes, 14), oi_history, root / "reports" / "sol_market_dashboard.svg")

    db = SupabaseRest(settings.supabase_url, settings.supabase_service_role_key)
    market_run = next((x for x in ingestion_result.get("ingestions", []) if x.get("source") == "binance_qwenpaw"), {})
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
            "provider": "QwenPaw", "manifest": bundle["manifest"],
            "snapshot_directory": "data/binance/latest", "task_slot": task_slot,
        },
    }
    saved = db.insert("market_reports", [row])
    return {
        "report_saved": bool(saved), "report_id": saved[0].get("id") if saved else None,
        "signals_generated": len(signals), "data_freshness": quality["freshness"],
        "snapshot_age_minutes": quality["snapshot_age_minutes"],
        "readme": "README.md", "chart": "reports/sol_market_dashboard.svg",
    }
