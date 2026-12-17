"""Deterministic multi-timeframe SOL report renderer and Supabase report writer."""
from __future__ import annotations

import csv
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




SIGNAL_FIELDS = [
    "signal_id", "created_at", "signal_source", "validation_source", "inst_id",
    "direction", "entry_price", "tp_price", "sl_price", "entry_deadline",
    "entry_status", "entry_triggered_at", "entry_trigger_price", "result_deadline",
    "tp_status", "tp_triggered_at", "sl_status", "sl_triggered_at",
    "final_status", "last_checked_at", "data_status", "analysis_summary",
    "smart_money_bias", "whale_bias", "technical_confluence", "risk_review",
]


def _load_probability_stats(root: Path) -> dict | None:
    path = root / "data" / "statistics.json"
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _append_signal_records(root: Path, signals: list[dict]) -> int:
    if not signals:
        return 0
    path = root / "data" / "signals.csv"
    if not path.is_file():
        raise RuntimeError("data/signals.csv is missing; refusing to discard generated signals")
    with path.open("r", newline="", encoding="utf-8-sig") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != SIGNAL_FIELDS:
            raise RuntimeError("data/signals.csv schema does not match the original 26-column contract")
        rows = list(reader)
    existing = {row.get("signal_id", "") for row in rows}
    appended = 0
    for signal in signals:
        triggered = _dt(signal["triggered_at"])
        side = str(signal["direction"]).upper()
        side_code = "L" if side == "LONG" else "S"
        signal_id = f"SOLUSDT-{side_code}-{triggered.strftime('%Y%m%dT%H%M%SZ')}-{signal['timeframe']}-{int(signal['rsi_threshold'])}"
        if signal_id in existing:
            continue
        row = {field: "" for field in SIGNAL_FIELDS}
        row.update({
            "signal_id": signal_id, "created_at": signal["triggered_at"],
            "signal_source": "SOLUSDT RSI14 market report", "validation_source": "OKX",
            "inst_id": "SOL-USDT-SWAP", "direction": side,
            "entry_price": f"{float(signal['entry_reference']):.2f}",
            "tp_price": f"{float(signal['take_profit']):.2f}",
            "sl_price": f"{float(signal['stop_loss']):.2f}",
            "entry_deadline": signal["entry_expires_at"],
            "entry_status": "PENDING", "final_status": "PENDING", "data_status": "PENDING",
            "analysis_summary": (
                f"RSI14 {signal['timeframe']} {side} threshold {signal['rsi_threshold']:.0f}; "
                f"RSI {signal['rsi_previous']:.2f}->{signal['rsi_current']:.2f}; "
                "limit entry at trigger-candle midpoint."
            ),
            "smart_money_bias": "见本轮报告市场结构；来源独立标注。",
            "whale_bias": "见本轮报告巨鲸模块；缺失时不推断方向。",
            "technical_confluence": "RSI14 threshold crossover; see report multi-timeframe structure.",
            "risk_review": "LIMIT midpoint; TP +1.2%; SL -2.5%; strategy entry validity 1h and outcome horizon 4h. Legacy validator remains unchanged: OKX 1m price-touch proxy, 2h post-entry window.",
        })
        rows.append(row)
        existing.add(signal_id)
        appended += 1
    if appended:
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=SIGNAL_FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
    return appended


def _select_all(db: SupabaseRest, table: str, params: dict, page_size: int = 1000) -> list[dict]:
    rows: list[dict] = []
    for offset in range(0, 5000, page_size):
        query = dict(params)
        query["limit"] = str(page_size)
        query["offset"] = str(offset)
        page = db.select(table, query)
        rows.extend(page)
        if len(page) < page_size:
            break
    return rows


def _load_whale_history(db: SupabaseRest, now: datetime) -> tuple[list[dict], list[dict]]:
    since = (now - timedelta(hours=8, minutes=30)).isoformat()
    snapshots = _select_all(db, "whale_position_snapshots", {
        "select": "whale_account_id,exchange,symbol,position_side,position_size,mark_price,notional_usd,leverage,unrealized_pnl,captured_at,metadata",
        "symbol": "eq.SOLUSDT", "captured_at": f"gte.{since}", "order": "captured_at.desc",
    })
    accounts = _select_all(db, "whale_accounts", {
        "select": "id,exchange,account_key,account_label", "is_tracked": "eq.true", "order": "id.asc",
    }, page_size=500)
    return snapshots, accounts


def _build_whale_report(snapshots: list[dict], accounts: list[dict]) -> tuple[str, list[str], list[dict]]:
    account_map = {int(row["id"]): row for row in accounts if row.get("id") is not None}
    grouped: dict[tuple[int, str, str], list[dict]] = {}
    for row in snapshots:
        try:
            account_id = int(row["whale_account_id"])
            side = str(row["position_side"]).upper()
            if side in {"LONG", "SHORT"} and row.get("symbol") == "SOLUSDT":
                grouped.setdefault((account_id, str(row["exchange"]).lower(), side), []).append(row)
        except (KeyError, TypeError, ValueError):
            continue
    current_positions = []
    for (account_id, exchange, side), history in grouped.items():
        history.sort(key=lambda x: _dt(x["captured_at"]))
        current = history[-1]
        if float(current.get("notional_usd") or 0) > 500000:
            current_positions.append((account_id, exchange, side, current, history))
    current_positions.sort(key=lambda x: float(x[3].get("notional_usd") or 0), reverse=True)
    lines, records = [], []
    periods = (("15m", timedelta(minutes=15), timedelta(minutes=20)),
               ("2h", timedelta(hours=2), timedelta(minutes=45)),
               ("4h", timedelta(hours=4), timedelta(minutes=45)),
               ("8h", timedelta(hours=8), timedelta(minutes=60)))
    for account_id, exchange, side, current, history in current_positions:
        account = account_map.get(account_id, {})
        key = str(account.get("account_key") or account.get("account_label") or account_id)
        label = str(account.get("account_label") or key)
        metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
        url = metadata.get("account_url")
        account_label = f"[{label}]({url})" if url else label
        values = {}
        numeric_changes = {}
        current_time = _dt(current["captured_at"])
        for period, delta, tolerance in periods:
            target = current_time - delta
            candidates = [x for x in history if _dt(x["captured_at"]) <= target]
            baseline = max(candidates, key=lambda x: _dt(x["captured_at"])) if candidates else None
            if baseline is None or target - _dt(baseline["captured_at"]) > tolerance:
                values[period] = "历史基准不足"
                numeric_changes[period] = None
            else:
                size_delta = abs(float(current.get("position_size") or 0)) - abs(float(baseline.get("position_size") or 0))
                notional_delta = float(current.get("notional_usd") or 0) - float(baseline.get("notional_usd") or 0)
                values[period] = f"{size_delta:+,.2f} SOL / {notional_delta:+,.0f} USD"
                numeric_changes[period] = {"size": size_delta, "notional": notional_delta}
        event = metadata.get("last_event") or "无事件标签"
        notional = float(current.get("notional_usd") or 0)
        lines.append(
            f"| {exchange} | {account_label} | {side} | {notional:,.0f} | {_fmt(current.get('leverage'), 2, 'x')} | "
            f"{_fmt(current.get('unrealized_pnl'), 0)} | {values['15m']} | {values['2h']} | {values['4h']} | {values['8h']} | {event} |"
        )
        records.append({"exchange": exchange, "account_key": key, "direction": side, "notional_usd": notional,
                        "position_size": current.get("position_size"), "leverage": current.get("leverage"),
                        "unrealized_pnl": current.get("unrealized_pnl"), "captured_at": current.get("captured_at"),
                        "period_changes": values, "period_change_values": numeric_changes, "last_event": event})
    if not lines:
        lines = ["| — | — | — | — | — | — | — | — | — | — | 当前没有可验证的合格仓位快照 |"]
        summary = "最近8小时没有可验证的单仓名义价值严格大于500,000 USDT的当前仓位快照。"
    else:
        longs = sum(x["direction"] == "LONG" for x in records)
        shorts = sum(x["direction"] == "SHORT" for x in records)
        latest = max(_dt(x["captured_at"]) for x in records).isoformat()
        summary = f"当前合格仓位 {len(records)} 个：多头 {longs} 个、空头 {shorts} 个；最近快照时间 {latest}。"
    return summary, lines, records


def _build_whale_aggregate(records: list[dict], oi_rows: list[dict]) -> list[str]:
    """Summarize qualifying whale positions and compare only exchange-matched OI.

    OI is single-sided market open interest; long and short whale notionals are
    compared independently rather than added together.
    """
    if not records:
        return ["当前没有可聚合的合格巨鲸仓位。"]
    totals = {}
    for side in ("LONG", "SHORT"):
        side_rows = [x for x in records if x["direction"] == side]
        totals[side] = {
            "count": len(side_rows),
            "size": sum(abs(float(x.get("position_size") or 0)) for x in side_rows),
            "notional": sum(float(x.get("notional_usd") or 0) for x in side_rows),
        }
    count_all = sum(x["count"] for x in totals.values())
    size_all = sum(x["size"] for x in totals.values())
    usd_all = sum(x["notional"] for x in totals.values())
    lines = [
        "| 方向 | 仓位数 | SOL数量 | 名义价值(USD) | 仓位数占比 | SOL数量占比 | 名义价值占比 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for side in ("LONG", "SHORT"):
        x = totals[side]
        lines.append(f"| {side} | {x['count']} | {_fmt(x['size'],2)} | {_fmt(x['notional'],0)} | {_fmt(x['count']/count_all*100,2,'%')} | {_fmt(x['size']/size_all*100 if size_all else None,2,'%')} | {_fmt(x['notional']/usd_all*100 if usd_all else None,2,'%')} |")
    lines.append(f"| 合计 | {count_all} | {_fmt(size_all,2)} | {_fmt(usd_all,0)} | 100.00% | 100.00% | 100.00% |")
    lines.extend([
        "",
        f"多空名义价值比（LONG / SHORT）：{_fmt(totals['LONG']['notional']/totals['SHORT']['notional'] if totals['SHORT']['notional'] else None,3)} : 1。",
        "",
        "| 交易所 | 多头仓位数 | 多头SOL | 多头名义价值(USD) | 空头仓位数 | 空头SOL | 空头名义价值(USD) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    exchanges = sorted({x["exchange"] for x in records})
    for exchange in exchanges:
        long_rows = [x for x in records if x["exchange"] == exchange and x["direction"] == "LONG"]
        short_rows = [x for x in records if x["exchange"] == exchange and x["direction"] == "SHORT"]
        lines.append(f"| {exchange} | {len(long_rows)} | {_fmt(sum(abs(float(x.get('position_size') or 0)) for x in long_rows),2)} | {_fmt(sum(float(x.get('notional_usd') or 0) for x in long_rows),0)} | {len(short_rows)} | {_fmt(sum(abs(float(x.get('position_size') or 0)) for x in short_rows),2)} | {_fmt(sum(float(x.get('notional_usd') or 0) for x in short_rows),0)} |")
    lines.extend([
        "",
        "| 周期 | 多头SOL净变化 | 空头SOL净变化 | 多头名义价值净变化(USD) | 空头名义价值净变化(USD) |",
        "|---|---:|---:|---:|---:|",
    ])
    for period in ("15m", "2h", "4h", "8h"):
        changes = {side: {"size": 0.0, "notional": 0.0, "count": 0} for side in ("LONG", "SHORT")}
        for record in records:
            change = (record.get("period_change_values") or {}).get(period)
            if change is not None:
                side = record["direction"]
                changes[side]["size"] += float(change["size"])
                changes[side]["notional"] += float(change["notional"])
                changes[side]["count"] += 1
        lines.append(
            f"| {period} | {_fmt(changes['LONG']['size'],2) if changes['LONG']['count'] else '基准不足'} | "
            f"{_fmt(changes['SHORT']['size'],2) if changes['SHORT']['count'] else '基准不足'} | "
            f"{_fmt(changes['LONG']['notional'],0) if changes['LONG']['count'] else '基准不足'} | "
            f"{_fmt(changes['SHORT']['notional'],0) if changes['SHORT']['count'] else '基准不足'} |"
        )
    lines.append("说明：周期净变化按当前仍合格的账户/方向仓位逐个与历史快照比较；新进入门槛或已跌出门槛的账户不纳入该周期聚合，避免把不完整账户样本误报为全体巨鲸净流量。")
    oi_map = {str(x.get("exchange","")).lower(): x for x in oi_rows if x.get("interval") == "15m"}
    lines.extend([
        "",
        "| 交易所 | 巨鲸多头名义价值 | 巨鲸空头名义价值 | 市场OI名义价值 | 多头/OI | 空头/OI | 时间差 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for exchange in exchanges:
        long_usd = sum(float(x.get("notional_usd") or 0) for x in records if x["exchange"] == exchange and x["direction"] == "LONG")
        short_usd = sum(float(x.get("notional_usd") or 0) for x in records if x["exchange"] == exchange and x["direction"] == "SHORT")
        oi = oi_map.get(exchange)
        exchange_times = [_dt(x["captured_at"]) for x in records if x["exchange"] == exchange]
        gap = abs((max(exchange_times) - _dt(oi["captured_at"])).total_seconds()) / 60 if oi and exchange_times else None
        comparable = bool(oi and oi.get("oi_usd") and gap is not None and gap <= 15)
        lines.append(f"| {exchange} | {_fmt(long_usd,0)} | {_fmt(short_usd,0)} | {_fmt(oi.get('oi_usd'),0) if oi else '缺少该交易所OI'} | {_fmt(long_usd/float(oi['oi_usd'])*100,2,'%') if comparable else '不可比'} | {_fmt(short_usd/float(oi['oi_usd'])*100,2,'%') if comparable else '不可比'} | {_fmt(gap,1,' min') if gap is not None else '—'} |")
    return lines


def _probability_report(stats: dict | None, now: datetime) -> str:
    if not stats:
        return "未找到原有 data/statistics.json；统计文件尚未恢复或读取失败。"
    generated = stats.get("generated_at")
    age_text = "更新时间未知"
    if generated:
        age = max(0.0, (now - _dt(generated)).total_seconds() / 3600)
        age_text = f"统计更新时间：{_dt(generated).astimezone(UTC8).strftime('%Y-%m-%d %H:%M:%S UTC+8')}（距今 {age:.1f} 小时）"
    entry, post = stats.get("entry") or {}, stats.get("post_entry") or {}
    def pct(value):
        return _fmt(float(value) * 100, 2, "%") if value is not None else "—"
    lines = [
        age_text, f"验证来源：{stats.get('validation_source', '—')}；合约：{stats.get('instrument', '—')}",
        f"方法：{stats.get('methodology', '—')}", "",
        "| 统计项目 | 样本数 | 结果 | 概率 |", "|---|---:|---:|---:|",
        f"| 入场价触及 | {entry.get('evaluated', '—')} | 触及 {entry.get('price_touched', '—')} / 过期 {entry.get('expired', '—')} | {pct(entry.get('touch_probability'))} |",
        f"| 入场后止盈触及 | {post.get('evaluated', '—')} | TP {post.get('win', '—')} / SL {post.get('loss', '—')} | {pct(post.get('tp_probability'))} |",
        f"| 入场后止损触及 | {post.get('evaluated', '—')} | SL {post.get('loss', '—')} | {pct(post.get('sl_probability'))} |",
        f"| 评估期内TP/SL均未触及 | {post.get('evaluated', '—')} | {post.get('expired_tp_sl', '—')} | {pct(post.get('no_touch_probability'))} |",
        f"| 双触及/无法判定 | {post.get('ambiguous', '—')} | 同一分钟TP与SL均触及 | — |", "",
        "| 方向 | 总信号 | 入场已评估 | 入场触及率 | 入场后评估 | TP触及概率 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for direction in ("LONG", "SHORT"):
        row = (stats.get("direction") or {}).get(direction) or {}
        lines.append(f"| {direction} | {row.get('total', '—')} | {row.get('entry_evaluated', '—')} | {pct(row.get('entry_touch_probability'))} | {row.get('post_entry_evaluated', '—')} | {pct(row.get('tp_probability'))} |")
    lines.extend([
        "",
        "原有验证器在入场价触及后固定评估2小时；当前RSI策略报告的策略观察期为4小时，因此本表不能解释为该4小时策略的胜率。",
        "注意：这是OKX 1m K线价格触及代理统计，不是Binance真实成交记录或账户盈亏。",
    ])
    return "\n".join(lines)


def _build_report(settings, task_slot: str, ingestion_result: dict, bundle: dict, whale_snapshots: list[dict] | None = None, whale_accounts: list[dict] | None = None, probability_stats: dict | None = None, signals_appended: int = 0) -> tuple[str, dict, dict, list[dict]]:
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
        (x["structure_type"], x.get("trader_group", "top_trader"), x["interval"]): x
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
    all_account_lines = []
    top_trader_lines = []
    for tf in STRUCTURE_WINDOWS:
        all_accounts = structures.get(("account_ratio", "all_accounts", tf), {})
        all_meta = all_accounts.get("metadata") or {}
        all_account_lines.append(
            f"| {tf} | {_fmt(all_meta.get('baseline_long_ratio') * 100 if all_meta.get('baseline_long_ratio') is not None else None, 2, '%')} → {_fmt(all_accounts.get('long_ratio') * 100 if all_accounts.get('long_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(all_meta.get('baseline_short_ratio') * 100 if all_meta.get('baseline_short_ratio') is not None else None, 2, '%')} → {_fmt(all_accounts.get('short_ratio') * 100 if all_accounts.get('short_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(all_meta.get('baseline_long_short_ratio'), 3)} → {_fmt(all_accounts.get('long_short_ratio'), 3)} | {_fmt(all_meta.get('long_short_ratio_change'), 3)} |"
        )
        acct = structures.get(("account_ratio", "top_trader", tf), {})
        pos = structures.get(("position_ratio", "top_trader", tf), {})
        acct_meta, pos_meta = acct.get("metadata") or {}, pos.get("metadata") or {}
        top_trader_lines.append(
            f"| {tf} | {_fmt(acct_meta.get('baseline_long_ratio') * 100 if acct_meta.get('baseline_long_ratio') is not None else None, 2, '%')} → {_fmt(acct.get('long_ratio') * 100 if acct.get('long_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(acct_meta.get('baseline_short_ratio') * 100 if acct_meta.get('baseline_short_ratio') is not None else None, 2, '%')} → {_fmt(acct.get('short_ratio') * 100 if acct.get('short_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(acct_meta.get('baseline_long_short_ratio'), 3)} → {_fmt(acct.get('long_short_ratio'), 3)} ({_fmt(acct_meta.get('long_short_ratio_change'), 3)}) | "
            f"{_fmt(pos_meta.get('baseline_long_ratio') * 100 if pos_meta.get('baseline_long_ratio') is not None else None, 2, '%')} → {_fmt(pos.get('long_ratio') * 100 if pos.get('long_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(pos_meta.get('baseline_short_ratio') * 100 if pos_meta.get('baseline_short_ratio') is not None else None, 2, '%')} → {_fmt(pos.get('short_ratio') * 100 if pos.get('short_ratio') is not None else None, 2, '%')} | "
            f"{_fmt(pos_meta.get('baseline_long_short_ratio'), 3)} → {_fmt(pos.get('long_short_ratio'), 3)} ({_fmt(pos_meta.get('long_short_ratio_change'), 3)}) |"
        )

    oi_lines = []
    for tf in OI_WINDOWS:
        row = oi.get(tf, {})
        meta = row.get("metadata") or {}
        oi_lines.append(
            f"| {tf} | {_fmt(meta.get('baseline_oi_usd'), 0)} → {_fmt(row.get('oi_usd'), 0)} | "
            f"{_fmt(row.get('oi_change_usd'), 0)} ({_fmt(row.get('oi_change_usd_pct'), 2, '%')}) | "
            f"{_fmt(meta.get('baseline_oi_contracts'), 2)} → {_fmt(row.get('oi_contracts'), 2)} | "
            f"{_fmt(row.get('oi_change'), 2)} ({_fmt(row.get('oi_change_pct'), 2, '%')}) |"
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
    all_datasets_ok = all(x.get("status") == "ok" for x in datasets.values()) and len(datasets) == 8
    market_run = next(
        (x for x in ingestion_result.get("ingestions", []) if x.get("source") == "binance_qwenpaw"),
        {},
    )
    whale_attempt = next(
        (x for x in ingestion_result.get("ingestions", []) if x.get("source") in {"whale_gateway", "traderspy"}),
        None,
    )
    whale_run = whale_attempt if whale_attempt and whale_attempt.get("status") == "success" else None
    whale_text, whale_lines, whale_records = _build_whale_report(whale_snapshots or [], whale_accounts or [])
    whale_aggregate_lines = _build_whale_aggregate(whale_records, payload["open_interest"])
    if whale_run:
        whale_text = f"本次TraderSpy巨鲸扫描成功，收到 {whale_run.get('records_received', 0)} 条合格持仓记录；{whale_text}"
    elif whale_attempt:
        whale_text = f"本次TraderSpy扫描状态：{whale_attempt.get('status', 'unknown')}；{whale_attempt.get('reason') or whale_attempt.get('error') or ''} {whale_text}"
    probability_text = _probability_report(probability_stats, now)
    all_account_data = [x for x in payload["market_structure"] if x.get("trader_group") == "all_accounts"]
    quality = {
        "manifest_status": manifest.get("status"),
        "snapshot_collected_at": manifest.get("collected_at"),
        "snapshot_age_minutes": round(age_minutes, 2),
        "freshness": freshness_label,
        "closed_candles": {tf: len(candle_rows[tf]) for tf in TIMEFRAMES},
        "all_eight_datasets_ok": all_datasets_ok,
        "dataset_groups_present": len(datasets),
        "open_candles_excluded": True,
        "liquidation_data_available": False,
        "whale_account_data_available": bool(whale_records),
        "whale_scan_included_in_this_run": bool(whale_run),
        "whale_scan_status": whale_attempt.get("status") if whale_attempt else "not_run",
        "whale_qualified_positions_in_latest_history": len(whale_records),
        "whale_history_rows_8h": len(whale_snapshots or []),
        "all_market_account_ratio_available": bool(all_account_data),
        "top_trader_account_and_position_ratios_available": any(x.get("trader_group") == "top_trader" for x in payload["market_structure"]),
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
        "historical_probability": (probability_stats or {}).get("post_entry"),
        "probability_note": "读取原有 data/statistics.json；原有验证器为OKX 1m价格触及，入场触及后固定评估2小时；脚本、CSV字段、状态机和公式未改动。",
    }
    structure_json = {
        "timeframes": features,
        "derivatives": {
            "open_interest": payload["open_interest"],
            "taker_flow": payload["taker_flow"],
            "top_trader_ratios": [x for x in payload["market_structure"] if x.get("trader_group") == "top_trader"],
            "all_market_account_ratio": all_account_data,
        },
        "orderbook": {
            "best_bid": best_bid, "best_ask": best_ask, "spread": spread,
            "spread_bps": spread_bps, "bid_depth_top20_usd": bid_depth,
            "ask_depth_top20_usd": ask_depth, "depth_imbalance": depth_imbalance,
        },
        "funding": funding,
    }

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

| 周期 | OI名义价值：窗口起点 → 当前(USD) | 名义价值变化(USD/%) | OI数量：窗口起点 → 当前(SOL) | 数量变化(SOL/%) |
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

| 周期 | 多头账户占比：起点 → 当前 | 空头账户占比：起点 → 当前 | 账户多空比：起点 → 当前 | 多空比变化 |
|---|---:|---:|---:|---:|
{chr(10).join(all_account_lines)}

说明：数据来自Binance globalLongShortAccountRatio，代表全市场账户比例，不是持仓数量比例。

### Binance Top Trader账户与持仓多空比

| 周期 | 多头账户占比：起点 → 当前 | 空头账户占比：起点 → 当前 | 账户多空比：起点 → 当前（变化） | 多头持仓占比：起点 → 当前 | 空头持仓占比：起点 → 当前 | 持仓多空比：起点 → 当前（变化） |
|---|---:|---:|---:|---:|---:|---:|
{chr(10).join(top_trader_lines)}

## 4. 巨鲸持仓监测

筛选标准：单个SOL永续仓位名义价值严格大于500,000 USDT，多空分开统计；覆盖Binance、Hyperliquid、Bybit、OKX。

| 交易所 | Wallet地址/账户标识 | 方向 | 名义价值(USD) | 杠杆 | 未实现盈亏(USD) | 15m仓位净变化 | 2h仓位净变化 | 4h仓位净变化 | 8h仓位净变化 | TraderSpy最近事件 |
|---|---|---|---:|---:|---:|---|---|---|---|---|
{chr(10).join(whale_lines)}

{whale_text}

### 4.2 巨鲸多空汇总与交易所分布

{chr(10).join(whale_aggregate_lines)}

说明：当前聚合仅统计最新快照中仍满足单仓名义价值严格大于500,000 USDT的仓位。交易所OI占比仅在同一交易所且OI与巨鲸快照时间差不超过15分钟时计算；若无该交易所OI或时间不匹配，标记为不可比。多头和空头分别除以该市场单边OI，不将多空gross exposure相加后冒充OI份额。

说明：各周期仓位数量净变化由当前快照与该周期前最近一条快照计算；名义价值变化同时受价格变动影响。TraderSpy当前持仓接口返回的是仓位快照和事件标签，不是逐笔成交回报，因此这里不会把仓位净变化伪称为实际成交明细。

## 5. 关键价格区域

| 观察窗口 | 支撑区域 | 阻力区域 | 计算口径 |
|---|---:|---:|---|
| 第一组：未来4h观察 | {_fmt(level_4h['support'])} | {_fmt(level_4h['resistance'])} | 最近16根已收盘15m K线中的最近确认摆动点 |
| 第二组：未来8h观察 | {_fmt(level_8h['support'])} | {_fmt(level_8h['resistance'])} | 最近8根已收盘1h K线中的最近确认摆动点 |

说明：以上是基于已收盘K线识别的候选结构位，不是价格预测或保证触及的目标位。算法要求左右各2根K线确认局部高低点；没有有效候选时显示“—”，不以简单区间极值冒充支撑/阻力。

## 6. 历史概率统计

{probability_text}

本报告只读取原有统计结果，不重新计算、不覆盖统计文件，也不修改原有验证算法。

## 7. 正式交易指令（RSI趋势策略）

规则保持不变：RSI(14)上穿50/70触发独立多头信号；下穿50/30触发独立空头信号。限价参考入场价为触发K线中点；止盈1.2%，止损2.5%；挂单有效1小时，成交后观察止盈止损4小时。

| 周期 | 委托类型 | 方向 | RSI阈值 | 限价入场 | 止盈价 | 止损价 | 盈亏比(R/R) | 挂单有效期 | 触发时间 |
|---|---|---|---:|---:|---:|---:|---:|---|---|
{chr(10).join(signal_lines)}

{ "⚠️ 当前快照已过期或时钟异常，所有新开仓指令均被阻断。" if not fresh else "未触发信号时保持观望，不强制生成交易指令。" }

本轮新增写入原有概率统计CSV：{signals_appended} 条。

## 8. 数据质量审计

| 审计项目 | 状态 / 结果 |
|---|---|
| 交易标的 | {manifest.get("symbol")} |
| QwenPaw manifest | {manifest.get("status")} |
| 八类数据集 | {len(datasets)}/8（{"全部通过" if all_datasets_ok else "尚未全部接入/通过"}） |
| 快照采集时间 | {collected_local} |
| 快照年龄 | {age_minutes:.1f} 分钟 |
| 数据新鲜度 | {freshness_label}（新开仓信号要求不超过30分钟） |
| 未收盘K线 | 已过滤 |
| OI窗口 | 15m / 30m / 1h / 2h / 4h / 8h |
| 主动买卖窗口 | 15m / 1h / 4h / 8h |
| 全市场账户多空比 | {"已接入" if all_account_data else "未接入"} |
| Top Trader账户/持仓比例 | 已接入 |
| 个体巨鲸扫描 | {whale_attempt.get("status", "本次任务未执行") if whale_attempt else "本次任务未执行"} |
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


def _closed_positions_section(db: SupabaseRest, now: datetime) -> tuple[str, int]:
    since = (now - timedelta(hours=8)).isoformat()
    rows = _select_all(db, "whale_closed_positions", {
        "select": "exchange,account_key,account_label,position_side,position_size,entry_price,close_price,leverage,realized_pnl,roi,notional_usd,closed_at,trader_url",
        "closed_at": f"gte.{since}", "notional_usd": "gt.500000", "order": "closed_at.desc",
    }, page_size=500)
    lines = []
    for row in rows:
        account = row.get("account_label") or row.get("account_key") or "—"
        if row.get("trader_url"):
            account = f"[{account}]({row['trader_url']})"
        lines.append(
            f"| {row.get('exchange','—')} | {account} | {row.get('position_side','—')} | "
            f"{_fmt(row.get('position_size'),2)} SOL | {_fmt(row.get('notional_usd'),0)} | "
            f"{_fmt(row.get('entry_price'),3)} | {_fmt(row.get('close_price'),3)} | "
            f"{_fmt(row.get('leverage'),1,'x')} | {_fmt(row.get('realized_pnl'),2)} | "
            f"{_fmt(row.get('roi'),2,'%')} | {row.get('closed_at','—')} |"
        )
    if not lines:
        lines = ["| — | — | — | — | — | — | — | — | — | — | 最近8小时没有可验证的合格平仓记录 |"]
    section = (
        "### 4.1 最近8小时已平仓巨鲸仓位记录（position级）\n\n"
        "| 交易所 | 账户 | 方向 | 数量 | 名义价值(USD) | 开仓价 | 平仓价 | 杠杆 | 已实现盈亏(USD) | ROI | 平仓时间(UTC) |\n"
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|\n"
        + "\n".join(lines)
        + "\n\n说明：该表为TraderSpy已平仓position级记录，不是交易所逐笔fill明细；按单仓名义价值严格大于500,000 USDT筛选。"
    )
    return section, len(rows)


def generate_market_report(settings, task_slot: str, ingestion_result: dict) -> dict:
    root = Path(__file__).resolve().parents[2]
    db = SupabaseRest(settings.supabase_url, settings.supabase_service_role_key)
    now = datetime.now(timezone.utc)
    whale_snapshots, whale_accounts = _load_whale_history(db, now)
    probability_stats = _load_probability_stats(root)
    bundle = load_bundle(settings.snapshot_dir)
    markdown, quality, payload, signals = _build_report(
        settings, task_slot, ingestion_result, bundle,
        whale_snapshots=whale_snapshots, whale_accounts=whale_accounts,
        probability_stats=probability_stats,
    )
    closed_section, closed_count = _closed_positions_section(db, now)
    closed_attempt = next((x for x in ingestion_result.get("ingestions", []) if x.get("source") == "traderspy_closed_positions"), None)
    quality["closed_whale_scan_status"] = closed_attempt.get("status") if closed_attempt else "not_run"
    quality["closed_whale_positions_last_8h"] = closed_count
    quality["closed_whale_pagination_incomplete"] = bool(closed_attempt and closed_attempt.get("pagination_incomplete"))
    markdown = markdown.replace("## 5. 关键价格区域", closed_section + "\n\n## 5. 关键价格区域")
    signals_appended = _append_signal_records(root, signals)
    markdown = markdown.replace(
        "本轮新增写入原有概率统计CSV：0 条。",
        f"本轮新增写入原有概率统计CSV：{signals_appended} 条。",
    )
    if closed_attempt:
        audit_row = f"| 已平仓巨鲸记录同步 | {closed_attempt.get('status')}（保存 {closed_attempt.get('records_saved', 0)} 条；分页未完成：{closed_attempt.get('pagination_incomplete', False)}） |\n"
        marker = "| 个体巨鲸扫描 |"
        pos = markdown.find(marker)
        if pos >= 0:
            end = markdown.find("\n", pos)
            markdown = markdown[:end+1] + audit_row + markdown[end+1:]
    (root / "README.md").write_text(markdown, encoding="utf-8")

    market_payload = build_market_payload(bundle, settings.symbol)
    candle_rows = market_payload["candles"]["15m"]
    from sol_market.indicators import rsi
    closes = [float(x["close"]) for x in candle_rows]
    oi_history = bundle["files"]["open_interest.json"]["data"]["history_5m"]
    _svg_chart(candle_rows, rsi(closes, 14), oi_history, root / "reports" / "sol_market_dashboard.svg")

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
        "trade_decision": payload["trade_decision"] | {"signals_appended_to_probability_csv": signals_appended},
        "data_quality": quality,
        "source_snapshot": {
            "provider": "QwenPaw", "manifest": bundle["manifest"],
            "snapshot_directory": "data/binance/latest", "task_slot": task_slot,
        },
    }
    saved = db.insert("market_reports", [row])
    return {
        "report_saved": bool(saved),
        "report_id": saved[0].get("id") if saved else None,
        "signals_generated": len(signals),
        "signals_appended": signals_appended,
        "data_freshness": quality["freshness"],
        "snapshot_age_minutes": quality["snapshot_age_minutes"],
        "whale_positions_in_history": len(whale_snapshots),
        "readme": "README.md", "chart": "reports/sol_market_dashboard.svg",
    }
