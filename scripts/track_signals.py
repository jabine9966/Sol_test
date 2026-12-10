#!/usr/bin/env python3
"""Validate signal price touches with OKX 1m candles and rebuild probability stats."""

from __future__ import annotations

import csv
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SIGNALS = ROOT / "data" / "signals.csv"
STATS = ROOT / "data" / "statistics.json"
BASE_URL = os.getenv("OKX_BASE_URL", "https://www.okx.com")
INST_ID = "SOL-USDT-SWAP"
BAR_MS = 60_000
FIELDS = [
    "signal_id", "created_at", "signal_source", "validation_source", "inst_id",
    "direction", "entry_price", "tp_price", "sl_price", "entry_deadline",
    "entry_status", "entry_triggered_at", "entry_trigger_price", "result_deadline",
    "tp_status", "tp_triggered_at", "sl_status", "sl_triggered_at",
    "final_status", "last_checked_at", "data_status", "analysis_summary",
    "smart_money_bias", "whale_bias", "technical_confluence", "risk_review",
]


def parse_time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp must include timezone: {value}")
    return dt.astimezone(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def floor_minute(dt: datetime) -> int:
    return int(dt.timestamp() * 1000) // BAR_MS * BAR_MS


def ceil_minute_ms(timestamp_ms: int) -> int:
    return ((timestamp_ms + BAR_MS - 1) // BAR_MS) * BAR_MS


def okx_candles(start_ms: int, end_ms: int) -> list[dict[str, Any]]:
    """Fetch the requested range from OKX history-candles, paging backwards."""
    if end_ms < start_ms:
        return []
    collected: dict[int, dict[str, Any]] = {}
    cursor = end_ms + BAR_MS
    for _ in range(12):
        params = urllib.parse.urlencode({
            "instId": INST_ID,
            "bar": "1m",
            "after": str(cursor),
            "limit": "100",
        })
        url = f"{BASE_URL}/api/v5/market/history-candles?{params}"
        req = urllib.request.Request(url, headers={"User-Agent": "Sol_test-signal-validator/1.0"})
        with urllib.request.urlopen(req, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("code") != "0":
            raise RuntimeError(f"OKX API error: {payload.get('code')} {payload.get('msg')}")
        rows = payload.get("data") or []
        if not rows:
            break
        oldest = None
        for row in rows:
            ts = int(row[0])
            oldest = ts if oldest is None else min(oldest, ts)
            if start_ms <= ts <= end_ms and len(row) >= 6:
                collected[ts] = {
                    "ts": ts, "open": float(row[1]), "high": float(row[2]),
                    "low": float(row[3]), "close": float(row[4]),
                    "confirm": str(row[8]) if len(row) > 8 else "1",
                }
        if oldest is None or oldest <= start_ms or len(rows) < 100:
            break
        if oldest >= cursor:
            break
        cursor = oldest
        time.sleep(0.12)
    return [collected[k] for k in sorted(collected)]


def complete_minute_coverage(candles: list[dict[str, Any]], start_ms: int, end_ms: int) -> bool:
    """Require every minute bucket in the requested closed interval."""
    if end_ms < start_ms:
        return True
    expected_first = (start_ms // BAR_MS) * BAR_MS
    expected_last = (end_ms // BAR_MS) * BAR_MS
    present = {c["ts"] for c in candles}
    # The current, not-yet-closed minute is excluded by callers.
    expected = range(expected_first, expected_last + 1, BAR_MS)
    return all(ts in present for ts in expected)


def number(row: dict[str, str], key: str) -> float:
    value = row.get(key, "")
    if value == "":
        raise ValueError(f"Missing numeric field {key}")
    result = float(value)
    if result <= 0:
        raise ValueError(f"Invalid positive price for {key}: {value}")
    return result


def set_incomplete(row: dict[str, str], now: str, reason: str) -> None:
    row["data_status"] = reason
    row["last_checked_at"] = now


def process_signal(row: dict[str, str], now_dt: datetime) -> None:
    now_ms = int(now_dt.timestamp() * 1000)
    now_s = iso(now_dt)
    row["last_checked_at"] = now_s
    row["validation_source"] = "OKX"
    row["inst_id"] = row.get("inst_id") or INST_ID

    try:
        direction = row["direction"].upper()
        if direction not in ("LONG", "SHORT"):
            raise ValueError("direction must be LONG or SHORT")
        entry = number(row, "entry_price")
        tp = number(row, "tp_price")
        sl = number(row, "sl_price")
        created_ms = int(parse_time(row["created_at"]).timestamp() * 1000)
        entry_deadline_ms = int(parse_time(row["entry_deadline"]).timestamp() * 1000)
        if direction == "LONG" and not (sl < entry < tp):
            raise ValueError("LONG prices must satisfy SL < entry < TP")
        if direction == "SHORT" and not (tp < entry < sl):
            raise ValueError("SHORT prices must satisfy TP < entry < SL")

        status = row.get("entry_status") or "PENDING"
        if status == "PENDING":
            # Use only 1m bars fully contained in the validity window. This avoids
            # counting a candle that began before creation or ended after expiry.
            start_bar_ms = ceil_minute_ms(created_ms)
            end_bar_ms = min(floor_minute(datetime.fromtimestamp(entry_deadline_ms / 1000, timezone.utc)) - BAR_MS,
                             floor_minute(datetime.fromtimestamp(now_ms / 1000, timezone.utc)) - BAR_MS)
            if end_bar_ms < start_bar_ms:
                row["data_status"] = "WAITING_FOR_CLOSED_CANDLES"
                return
            candles = okx_candles(start_bar_ms, end_bar_ms)
            if not complete_minute_coverage(candles, start_bar_ms, end_bar_ms):
                set_incomplete(row, now_s, "ENTRY_CANDLE_GAP")
                return
            hit = None
            for candle in candles:
                touched = candle["low"] <= entry if direction == "LONG" else candle["high"] >= entry
                if touched:
                    hit = candle
                    break
            if hit:
                hit_dt = datetime.fromtimestamp(hit["ts"] / 1000, timezone.utc)
                result_deadline = hit_dt + timedelta(hours=2)
                row["entry_status"] = "ENTRY_PRICE_TOUCHED"
                row["entry_triggered_at"] = iso(hit_dt)
                row["entry_trigger_price"] = str(entry)
                row["result_deadline"] = iso(result_deadline)
                row["tp_status"] = "NOT_TRIGGERED"
                row["sl_status"] = "NOT_TRIGGERED"
                row["final_status"] = "IN_PROGRESS"
                row["data_status"] = "OK"
            elif now_ms >= entry_deadline_ms:
                row["entry_status"] = "ENTRY_EXPIRED"
                row["final_status"] = "ENTRY_EXPIRED"
                row["tp_status"] = "NOT_APPLICABLE"
                row["sl_status"] = "NOT_APPLICABLE"
                row["data_status"] = "OK"
            else:
                row["data_status"] = "OK"
                return

        if row.get("entry_status") != "ENTRY_PRICE_TOUCHED":
            return

        hit_dt = parse_time(row["entry_triggered_at"])
        result_deadline_dt = parse_time(row["result_deadline"])
        result_deadline_ms = int(result_deadline_dt.timestamp() * 1000)
        # Start after the entry-touch minute to avoid assuming intraminute event order.
        result_start_ms = int(hit_dt.timestamp() * 1000) + BAR_MS
        result_end_ms = min(
            floor_minute(result_deadline_dt) - BAR_MS,
            floor_minute(datetime.fromtimestamp(now_ms / 1000, timezone.utc)) - BAR_MS,
        )
        if result_end_ms < result_start_ms:
            row["data_status"] = "WAITING_FOR_RESULT_CANDLES"
            return
        candles = okx_candles(result_start_ms, result_end_ms)
        if not complete_minute_coverage(candles, result_start_ms, result_end_ms):
            set_incomplete(row, now_s, "RESULT_CANDLE_GAP")
            return

        tp_hit = None
        sl_hit = None
        for candle in candles:
            if direction == "LONG":
                this_tp = candle["high"] >= tp
                this_sl = candle["low"] <= sl
            else:
                this_tp = candle["low"] <= tp
                this_sl = candle["high"] >= sl
            if this_tp and this_sl:
                row["tp_status"] = "AMBIGUOUS"
                row["sl_status"] = "AMBIGUOUS"
                row["final_status"] = "AMBIGUOUS"
                row["data_status"] = "OK"
                return
            if this_tp:
                tp_hit = candle
                break
            if this_sl:
                sl_hit = candle
                break

        if tp_hit:
            row["tp_status"] = "TRIGGERED"
            row["tp_triggered_at"] = iso(datetime.fromtimestamp(tp_hit["ts"] / 1000, timezone.utc))
            row["sl_status"] = "NOT_TRIGGERED"
            row["final_status"] = "WIN"
        elif sl_hit:
            row["sl_status"] = "TRIGGERED"
            row["sl_triggered_at"] = iso(datetime.fromtimestamp(sl_hit["ts"] / 1000, timezone.utc))
            row["tp_status"] = "NOT_TRIGGERED"
            row["final_status"] = "LOSS"
        elif now_ms >= result_deadline_ms:
            row["tp_status"] = "NOT_TRIGGERED"
            row["sl_status"] = "NOT_TRIGGERED"
            row["final_status"] = "EXPIRED_TP_SL"
        else:
            row["final_status"] = "IN_PROGRESS"
        row["data_status"] = "OK"

    except Exception as exc:
        set_incomplete(row, now_s, f"ERROR: {type(exc).__name__}: {exc}")


def probability(n: int, d: int) -> float | None:
    return round(n / d, 6) if d else None


def build_stats(rows: list[dict[str, str]], now: datetime) -> dict[str, Any]:
    entry_done = [r for r in rows if r.get("entry_status") in ("ENTRY_PRICE_TOUCHED", "ENTRY_EXPIRED")]
    post_done = [r for r in rows if r.get("final_status") in ("WIN", "LOSS", "EXPIRED_TP_SL", "AMBIGUOUS")]
    touched = sum(r.get("entry_status") == "ENTRY_PRICE_TOUCHED" for r in entry_done)
    expired = sum(r.get("entry_status") == "ENTRY_EXPIRED" for r in entry_done)
    wins = sum(r.get("final_status") == "WIN" for r in post_done)
    losses = sum(r.get("final_status") == "LOSS" for r in post_done)
    no_touch = sum(r.get("final_status") == "EXPIRED_TP_SL" for r in post_done)
    ambiguous = sum(r.get("final_status") == "AMBIGUOUS" for r in post_done)

    direction_stats: dict[str, Any] = {}
    for direction in ("LONG", "SHORT"):
        subset = [r for r in rows if r.get("direction", "").upper() == direction]
        de = [r for r in subset if r.get("entry_status") in ("ENTRY_PRICE_TOUCHED", "ENTRY_EXPIRED")]
        dp = [r for r in subset if r.get("final_status") in ("WIN", "LOSS", "EXPIRED_TP_SL", "AMBIGUOUS")]
        dt = sum(r.get("entry_status") == "ENTRY_PRICE_TOUCHED" for r in de)
        dw = sum(r.get("final_status") == "WIN" for r in dp)
        dl = sum(r.get("final_status") == "LOSS" for r in dp)
        direction_stats[direction] = {
            "total": len(subset),
            "entry_evaluated": len(de),
            "entry_touched": dt,
            "entry_expired": sum(r.get("entry_status") == "ENTRY_EXPIRED" for r in de),
            "entry_touch_probability": probability(dt, len(de)),
            "post_entry_evaluated": len(dp),
            "win": dw,
            "loss": dl,
            "tp_probability": probability(dw, len(dp)),
        }

    return {
        "generated_at": iso(now),
        "validation_source": "OKX",
        "instrument": INST_ID,
        "methodology": "OKX 1m candle price-touch validation; not Binance actual fills",
        "entry": {
            "evaluated": len(entry_done),
            "price_touched": touched,
            "expired": expired,
            "incomplete": sum(r.get("entry_status") == "PENDING" and r.get("data_status", "").startswith(("ENTRY_CANDLE_GAP", "ERROR")) for r in rows),
            "touch_probability": probability(touched, len(entry_done)),
        },
        "post_entry": {
            "evaluated": len(post_done),
            "win": wins,
            "loss": losses,
            "expired_tp_sl": no_touch,
            "ambiguous": ambiguous,
            "incomplete": sum(r.get("entry_status") == "ENTRY_PRICE_TOUCHED" and r.get("final_status") == "IN_PROGRESS" and r.get("data_status", "").endswith("GAP") for r in rows),
            "tp_probability": probability(wins, len(post_done)),
            "sl_probability": probability(losses, len(post_done)),
            "no_touch_probability": probability(no_touch, len(post_done)),
        },
        "direction": direction_stats,
    }


def main() -> int:
    if not SIGNALS.exists():
        print(f"Missing {SIGNALS}", file=sys.stderr)
        return 2
    with SIGNALS.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        rows = [{field: (r.get(field) or "") for field in FIELDS} for r in reader]
    now = datetime.now(timezone.utc)
    for row in rows:
        if row.get("final_status") in ("WIN", "LOSS", "ENTRY_EXPIRED", "EXPIRED_TP_SL", "AMBIGUOUS"):
            continue
        process_signal(row, now)

    with SIGNALS.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    stats = build_stats(rows, now)
    STATS.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
