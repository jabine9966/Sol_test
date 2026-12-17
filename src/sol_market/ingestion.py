"""Normalize provider payloads and persist auditable SOL market snapshots."""
from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta, timezone
from typing import Any

from sol_market.providers.qwenpaw import QwenPawSnapshotProvider
from sol_market.providers.gateway import WhaleDataGateway
from sol_market.supabase import SupabaseRest

TIMEFRAMES = {"5m", "15m", "30m", "1h", "2h", "4h"}
WINDOWS = {"5m", "15m", "30m", "1h", "2h", "4h", "8h"}
ALLOWED_EXCHANGES = {"binance", "hyperliquid", "bybit", "okx"}


def _timestamp(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be an ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from None
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat()


def _number(value: Any, field: str, *, optional: bool = True):
    if value is None and optional:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be numeric") from None
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite")
    return number


def _source_status_ok(payload: dict):
    status = payload.get("source_status")
    if not isinstance(status, dict):
        raise ValueError("source_status must be an object")
    for source, state in status.items():
        if isinstance(state, dict):
            value = str(state.get("status", "unknown")).lower()
            if value in {"error", "failed", "stale", "blocked", "unavailable"}:
                raise ValueError(f"data source {source} is not healthy: {value}")
        elif isinstance(state, str) and state.lower() in {"error", "failed", "stale", "blocked", "unavailable"}:
            raise ValueError(f"data source {source} is not healthy: {state}")


def normalize_market_payload(payload: dict, symbol: str = "SOLUSDT") -> dict[str, list[dict]]:
    if not isinstance(payload, dict):
        raise ValueError("market payload must be an object")
    as_of = _timestamp(payload.get("as_of"), "as_of")
    _source_status_ok(payload)
    normalized: dict[str, list[dict]] = {
        "market_candles": [], "oi_snapshots": [], "taker_flow_snapshots": [],
        "market_structure_snapshots": [], "funding_rate_snapshots": [], "liquidation_snapshots": [],
    }
    candles = payload.get("candles")
    if not isinstance(candles, dict) or not candles:
        raise ValueError("candles must contain timeframe arrays")
    for timeframe, items in candles.items():
        if timeframe not in TIMEFRAMES or not isinstance(items, list):
            raise ValueError(f"unsupported candle timeframe or invalid array: {timeframe}")
        for item in items:
            row = {
                "source": item.get("source", "binance"), "exchange": item.get("exchange", "binance"),
                "symbol": item.get("symbol", symbol), "timeframe": timeframe,
                "open_time": _timestamp(item.get("open_time"), "candle.open_time"),
                "close_time": _timestamp(item.get("close_time"), "candle.close_time"),
                "open": _number(item.get("open"), "candle.open", optional=False),
                "high": _number(item.get("high"), "candle.high", optional=False),
                "low": _number(item.get("low"), "candle.low", optional=False),
                "close": _number(item.get("close"), "candle.close", optional=False),
                "volume": _number(item.get("volume"), "candle.volume"),
                "quote_volume": _number(item.get("quote_volume"), "candle.quote_volume"),
                "trade_count": item.get("trade_count"),
            }
            if row["high"] < max(row["open"], row["close"], row["low"]) or row["low"] > min(row["open"], row["close"], row["high"]):
                raise ValueError("candle OHLC values are inconsistent")
            if datetime.fromisoformat(row["close_time"]) < datetime.fromisoformat(row["open_time"]):
                raise ValueError("candle close_time precedes open_time")
            if datetime.fromisoformat(row["close_time"]) > datetime.fromisoformat(as_of):
                raise ValueError("candle close_time is later than market as_of")
            normalized["market_candles"].append(row)
    if not normalized["market_candles"]:
        raise ValueError("market gateway returned no candle records")

    open_interest = payload.get("open_interest", []) or []
    taker_flow = payload.get("taker_flow", []) or []
    if not open_interest:
        raise ValueError("market payload returned no open-interest records")
    if not taker_flow:
        raise ValueError("market payload returned no taker-flow records")

    for item in open_interest:
        interval = item.get("interval", item.get("window"))
        if interval not in WINDOWS:
            raise ValueError(f"unsupported open-interest interval: {interval}")
        normalized["oi_snapshots"].append({
            "source": item.get("source", "binance"), "exchange": item.get("exchange", "binance"),
            "symbol": item.get("symbol", symbol), "oi_contracts": _number(item.get("oi_contracts"), "oi_contracts"),
            "oi_usd": _number(item.get("oi_usd"), "oi_usd"), "oi_change": _number(item.get("oi_change"), "oi_change"),
            "oi_change_pct": _number(item.get("oi_change_pct"), "oi_change_pct"), "interval": interval,
            "captured_at": _timestamp(item.get("captured_at", as_of), "oi.captured_at"),
            "metadata": item.get("metadata") or {},
        })
    for item in taker_flow:
        interval = item.get("interval", item.get("window"))
        if interval not in WINDOWS:
            raise ValueError(f"unsupported taker-flow interval: {interval}")
        normalized["taker_flow_snapshots"].append({
            "source": item.get("source", "binance"), "exchange": item.get("exchange", "binance"),
            "symbol": item.get("symbol", symbol), "interval": interval,
            "taker_buy_volume": _number(item.get("taker_buy_volume"), "taker_buy_volume"),
            "taker_sell_volume": _number(item.get("taker_sell_volume"), "taker_sell_volume"),
            "volume_delta": _number(item.get("volume_delta"), "volume_delta"),
            "cvd_value": _number(item.get("cvd_value"), "cvd_value"),
            "cvd_baseline": _timestamp(item["cvd_baseline"], "cvd_baseline") if item.get("cvd_baseline") else None,
            "captured_at": _timestamp(item.get("captured_at", as_of), "taker_flow.captured_at"),
            "metadata": item.get("metadata") or {},
        })
    for item in payload.get("market_structure", []) or []:
        interval = item.get("interval", item.get("window"))
        if interval not in WINDOWS:
            raise ValueError(f"unsupported market-structure interval: {interval}")
        structure_type = item.get("structure_type", "account_ratio")
        trader_group = {"all": "all_accounts", "top_traders": "top_trader"}.get(item.get("trader_group", "all_accounts"), item.get("trader_group", "all_accounts"))
        if structure_type not in {"account_ratio", "position_ratio", "long_short_ratio"}:
            raise ValueError(f"unsupported market-structure type: {structure_type}")
        if trader_group not in {"retail", "top_trader", "all_accounts", "unknown"}:
            raise ValueError(f"unsupported trader group: {trader_group}")
        normalized["market_structure_snapshots"].append({
            "source": item.get("source", "binance"), "exchange": item.get("exchange", "binance"),
            "symbol": item.get("symbol", symbol), "structure_type": structure_type,
            "trader_group": trader_group, "long_ratio": _number(item.get("long_ratio"), "long_ratio"),
            "short_ratio": _number(item.get("short_ratio"), "short_ratio"),
            "long_short_ratio": _number(item.get("long_short_ratio"), "long_short_ratio"),
            "interval": interval, "captured_at": _timestamp(item.get("captured_at", as_of), "market_structure.captured_at"),
            "metadata": item.get("metadata") or {},
        })
    for item in payload.get("funding", []) or []:
        normalized["funding_rate_snapshots"].append({
            "source": item.get("source", "binance"), "exchange": item.get("exchange", "binance"),
            "symbol": item.get("symbol", symbol), "funding_rate": _number(item.get("funding_rate"), "funding_rate"),
            "next_funding_time": _timestamp(item["next_funding_time"], "next_funding_time") if item.get("next_funding_time") else None,
            "interval": item.get("interval") or "funding_event",
            "captured_at": _timestamp(item.get("captured_at", as_of), "funding.captured_at"),
            "metadata": item.get("metadata") or {},
        })
    for item in payload.get("liquidations", []) or []:
        interval = item.get("interval", item.get("window"))
        if interval not in WINDOWS:
            raise ValueError(f"unsupported liquidation interval: {interval}")
        long_usd = _number(item.get("long_liquidation_usd"), "long_liquidation_usd")
        short_usd = _number(item.get("short_liquidation_usd"), "short_liquidation_usd")
        total = _number(item.get("total_liquidation_usd"), "total_liquidation_usd")
        if total is None and (long_usd is not None or short_usd is not None):
            total = (long_usd or 0) + (short_usd or 0)
        normalized["liquidation_snapshots"].append({
            "source": item.get("source", "binance"), "exchange": item.get("exchange", "binance"),
            "symbol": item.get("symbol", symbol), "long_liquidation_usd": long_usd,
            "short_liquidation_usd": short_usd, "total_liquidation_usd": total,
            "interval": interval, "captured_at": _timestamp(item.get("captured_at", as_of), "liquidation.captured_at"),
            "metadata": item.get("metadata") or {},
        })
    return normalized


def normalize_whale_payload(payload: dict, symbol: str = "SOLUSDT") -> list[dict]:
    if not isinstance(payload, dict) or not isinstance(payload.get("positions"), list):
        raise ValueError("whale payload must contain a positions array")
    as_of = _timestamp(payload.get("as_of"), "whale.as_of")
    rows = []
    for item in payload["positions"]:
        notional = _number(item.get("notional_usd"), "whale.notional_usd", optional=False)
        side = str(item.get("position_side", "")).upper()
        exchange = str(item.get("exchange", "")).lower()
        if notional <= 500000 or side not in {"LONG", "SHORT"} or exchange not in ALLOWED_EXCHANGES:
            continue
        account_key = item.get("account_key")
        if not isinstance(account_key, str) or not account_key.strip():
            raise ValueError("qualifying whale position is missing account_key")
        rows.append({
            "source": item.get("source", "traderspy"), "exchange": exchange,
            "account_key": account_key.strip(), "account_label": item.get("account_label"),
            "symbol": item.get("symbol", symbol), "position_side": side,
            "position_size": _number(item.get("position_size"), "whale.position_size"),
            "mark_price": _number(item.get("mark_price"), "whale.mark_price"),
            "notional_usd": notional, "leverage": _number(item.get("leverage"), "whale.leverage"),
            "unrealized_pnl": _number(item.get("unrealized_pnl"), "whale.unrealized_pnl"),
            "captured_at": _timestamp(item.get("captured_at", as_of), "whale.captured_at"),
            "metadata": {
                **(item.get("metadata") or {}),
                **{key: item[key] for key in ("last_event", "last_event_at", "opened_at", "account_url", "entry_price") if item.get(key) is not None},
            },
        })
    return rows


CONFLICTS = {
    "market_candles": "source,exchange,symbol,timeframe,open_time",
    "oi_snapshots": "source,exchange,symbol,interval,captured_at",
    "taker_flow_snapshots": "source,exchange,symbol,interval,captured_at",
    "market_structure_snapshots": "source,exchange,symbol,structure_type,trader_group,interval,captured_at",
    "funding_rate_snapshots": "source,exchange,symbol,captured_at",
    "liquidation_snapshots": "source,exchange,symbol,interval,captured_at",
    "whale_accounts": "source,exchange,account_key",
    "whale_position_snapshots": "whale_account_id,symbol,position_side,captured_at",
}


def _chunks(rows: list[dict], size: int = 300):
    for start in range(0, len(rows), size):
        yield rows[start:start + size]


def _persist_rows(db: SupabaseRest, table: str, rows: list[dict], run_id: int) -> int:
    prepared = []
    for row in rows:
        item = dict(row)
        item["ingestion_run_id"] = run_id
        prepared.append(item)
    saved = 0
    for batch in _chunks(prepared):
        saved += len(db.insert(table, batch, on_conflict=CONFLICTS[table]))
    return saved


def _start_run(db: SupabaseRest, source: str, module: str, task_slot: str) -> int:
    result = db.insert("data_ingestion_runs", [{
        "source": source, "module": module, "status": "running",
        "metadata": {"task_slot": task_slot},
    }])
    if not result or "id" not in result[0]:
        raise RuntimeError("Supabase did not return data_ingestion_runs.id")
    return int(result[0]["id"])


def _finish_run(db: SupabaseRest, run_id: int, status: str, received: int, saved: int, error: str | None = None):
    db.update("data_ingestion_runs", {"id": f"eq.{run_id}"}, {
        "finished_at": datetime.now(timezone.utc).isoformat(), "status": status,
        "records_received": received, "records_saved": saved, "error_message": error,
    })


def _upsert_whale_accounts(db: SupabaseRest, accounts: list[dict], seen_at: str) -> list[dict]:
    if not accounts:
        return []
    existing = db.select("whale_accounts", {
        "select": "id,source,exchange,account_key,first_seen_at", "limit": "5000",
    })
    first_seen = {
        (x["source"], x["exchange"], x["account_key"]): x["first_seen_at"]
        for x in existing
    }
    prepared = []
    for row in accounts:
        item = dict(row)
        key = (item["source"], item["exchange"], item["account_key"])
        item["first_seen_at"] = first_seen.get(key, seen_at)
        item["last_seen_at"] = seen_at
        prepared.append(item)
    saved = []
    for batch in _chunks(prepared):
        saved.extend(db.insert("whale_accounts", batch, on_conflict=CONFLICTS["whale_accounts"]))
    return saved


def ingest_market(settings, db: SupabaseRest, task_slot: str) -> dict:
    run_id = _start_run(db, "binance_qwenpaw", "market_snapshot", task_slot)
    received = saved = 0
    try:
        provider = QwenPawSnapshotProvider(settings.snapshot_dir)
        payload = provider.snapshot(settings.symbol)
        normalized = normalize_market_payload(payload, settings.symbol)
        for table, rows in normalized.items():
            received += len(rows)
            saved += _persist_rows(db, table, rows, run_id)
        _finish_run(db, run_id, "success", received, saved)
        return {
            "source": "binance_qwenpaw", "records_received": received, "records_saved": saved,
            "run_id": run_id, "tables": {table: len(rows) for table, rows in normalized.items()},
        }
    except Exception as exc:
        _finish_run(db, run_id, "failed", received, saved, f"{type(exc).__name__}: {exc}"[:1000])
        raise


def ingest_whales(settings, db: SupabaseRest, task_slot: str) -> dict:
    run_id = _start_run(db, "whale_gateway", "whale_positions", task_slot)
    received = saved = 0
    try:
        payload = WhaleDataGateway(settings.whale_data_gateway_url, settings.whale_data_gateway_token).positions()
        rows = normalize_whale_payload(payload, settings.symbol)
        received = len(rows)
        accounts = []
        seen = set()
        for row in rows:
            key = (row["source"], row["exchange"], row["account_key"])
            if key not in seen:
                seen.add(key)
                accounts.append({k: row[k] for k in ("source", "exchange", "account_key", "account_label")} | {"is_tracked": True})
        account_rows = _upsert_whale_accounts(db, accounts, datetime.now(timezone.utc).isoformat())
        account_ids = {(x["source"], x["exchange"], x["account_key"]): int(x["id"]) for x in account_rows}
        position_rows = []
        for row in rows:
            account_id = account_ids.get((row["source"], row["exchange"], row["account_key"]))
            if account_id is None:
                raise RuntimeError("Supabase did not return a whale account id")
            position_rows.append({
                "ingestion_run_id": run_id, "whale_account_id": account_id, "exchange": row["exchange"],
                "symbol": row["symbol"], "position_side": row["position_side"], "position_size": row["position_size"],
                "mark_price": row["mark_price"], "notional_usd": row["notional_usd"], "leverage": row["leverage"],
                "unrealized_pnl": row["unrealized_pnl"], "captured_at": row["captured_at"], "metadata": row["metadata"],
            })
        for batch in _chunks(position_rows):
            saved += len(db.insert("whale_position_snapshots", batch, on_conflict=CONFLICTS["whale_position_snapshots"]))
        _finish_run(db, run_id, "success", received, saved)
        return {"source": "whale_gateway", "status": "success", "records_received": received, "records_saved": saved, "accounts_upserted": len(account_rows), "run_id": run_id}
    except Exception as exc:
        _finish_run(db, run_id, "failed", received, saved, f"{type(exc).__name__}: {exc}"[:1000])
        raise


def ingest_closed_whales(settings, db: SupabaseRest, task_slot: str) -> dict:
    """Fetch up to two pages of newly closed qualifying positions once per hour."""
    now = datetime.now(timezone.utc)
    latest = db.select("data_ingestion_runs", {
        "select": "started_at,status,metadata", "source": "eq.traderspy_closed_positions",
        "order": "started_at.desc", "limit": "1",
    })
    previous = latest[0] if latest else {}
    previous_started = previous.get("started_at")
    previous_meta = previous.get("metadata") if isinstance(previous.get("metadata"), dict) else {}
    if previous_started:
        previous_dt = datetime.fromisoformat(previous_started.replace("Z", "+00:00"))
        if previous_meta.get("quota_reserve_reached") and previous_dt.astimezone(timezone.utc).date() == now.date():
            return {"source": "traderspy_closed_positions", "status": "skipped",
                    "reason": "daily quota reserve reached; paused until next UTC day"}
        age = (now - previous_dt).total_seconds()
        if previous.get("status") in {"success", "partial_success"} and age < 3600:
            return {"source": "traderspy_closed_positions", "status": "skipped",
                    "reason": "hourly cadence guard",
                    "next_scan_at": (previous_dt + timedelta(hours=1)).isoformat()}
        if previous.get("status") == "failed" and age < 60:
            return {"source": "traderspy_closed_positions", "status": "skipped",
                    "reason": "brief retry backoff after failed attempt"}

    if previous_meta.get("pagination_incomplete") and previous_meta.get("cursor_since"):
        since = str(previous_meta["cursor_since"])
        offset = int(previous_meta.get("next_offset") or 0)
    else:
        latest_closed = db.select("whale_closed_positions", {
            "select": "closed_at", "order": "closed_at.desc", "limit": "1",
        })
        since = latest_closed[0]["closed_at"] if latest_closed else (now - timedelta(hours=8)).isoformat()
        offset = 0

    run_id = _start_run(db, "traderspy_closed_positions", "closed_position_history", task_slot)
    received = saved = 0
    try:
        payload = WhaleDataGateway(settings.whale_data_gateway_url, settings.whale_data_gateway_token).closed_positions(since, offset)
        rate = payload.get("api_rate_limit") or {}
        remaining = rate.get("remaining")
        quota_reserve_reached = remaining is not None and str(remaining).isdigit() and int(remaining) < 60
        positions = payload["positions"]
        received = len(positions)
        accounts, seen = [], set()
        for item in positions:
            key = (item["exchange"], item["account_key"])
            if key not in seen:
                seen.add(key)
                accounts.append({
                    "source": "TraderSpy", "exchange": item["exchange"],
                    "account_key": item["account_key"], "account_label": item.get("account_name"),
                    "is_tracked": True,
                })
        account_rows = _upsert_whale_accounts(db, accounts, now.isoformat())
        account_ids = {(x["source"], x["exchange"], x["account_key"]): int(x["id"]) for x in account_rows}
        rows = []
        for item in positions:
            account_id = account_ids.get(("TraderSpy", item["exchange"], item["account_key"]))
            if account_id is None:
                found = db.select("whale_accounts", {
                    "select": "id", "source": "eq.TraderSpy", "exchange": f"eq.{item['exchange']}",
                    "account_key": f"eq.{item['account_key']}", "limit": "1",
                })
                account_id = int(found[0]["id"]) if found else None
            if account_id is None:
                raise RuntimeError("Supabase did not return closed-whale account id")
            event_material = "|".join(str(item.get(k) or "") for k in (
                "exchange", "account_id", "position_side", "opened_at", "closed_at", "position_size"
            ))
            event_key = hashlib.sha256(event_material.encode("utf-8")).hexdigest()
            rows.append({
                "source": "TraderSpy", "exchange": item["exchange"], "account_key": item["account_key"],
                "account_label": item.get("account_name"), "symbol": "SOLUSDT",
                "position_side": item["position_side"], "position_size": item["position_size"],
                "entry_price": item.get("entry_price"), "close_price": item.get("close_price"),
                "leverage": item.get("leverage"), "realized_pnl": item.get("realized_pnl"),
                "roi": item.get("roi"), "notional_usd": item["notional_usd"],
                "opened_at": item.get("opened_at"), "closed_at": item["closed_at"],
                "trader_url": item.get("trader_url"), "event_key": event_key,
                "ingestion_run_id": run_id,
                "metadata": {"trader_account_id": item.get("account_id"), "raw_position": item.get("raw_position")},
            })
        for batch in _chunks(rows):
            saved += len(db.insert("whale_closed_positions", batch, on_conflict="event_key"))
        pagination = payload.get("pagination") or {}
        incomplete = bool(pagination.get("possible_gap"))
        next_offset = int(pagination.get("next_offset") or (offset + 100))
        db.update("data_ingestion_runs", {"id": f"eq.{run_id}"}, {
            "metadata": {"task_slot": task_slot, "cursor_since": since,
                         "next_offset": next_offset if incomplete else 0,
                         "pagination_incomplete": incomplete, "pages_requested": pagination.get("pages_requested", 0),
                         "api_rate_limit": rate, "quota_reserve_reached": quota_reserve_reached},
        })
        status = "partial_success" if incomplete else "success"
        _finish_run(db, run_id, status, received, saved,
                    "More than two pages remain before the time watermark; pagination will continue next hourly run." if incomplete else None)
        return {"source": "traderspy_closed_positions", "status": status, "records_received": received,
                "records_saved": saved, "since": since, "offset": offset,
                "next_offset": next_offset if incomplete else None, "pagination_incomplete": incomplete,
                "quota_reserve_reached": quota_reserve_reached, "api_rate_limit": rate, "run_id": run_id,
                "record_type": "closed_position_level_not_individual_fills"}
    except Exception as exc:
        quota_error = "429" in str(exc) or "quota" in str(exc).lower() or "daily_limit_reached" in str(exc).lower()
        if quota_error:
            db.update("data_ingestion_runs", {"id": f"eq.{run_id}"}, {
                "metadata": {"task_slot": task_slot, "cursor_since": since, "next_offset": offset,
                             "pagination_incomplete": bool(previous_meta.get("pagination_incomplete")),
                             "quota_reserve_reached": True},
            })
        _finish_run(db, run_id, "failed", received, saved, f"{type(exc).__name__}: {exc}"[:1000])
        raise


def run_ingestion(settings, task_type: str, task_slot: str) -> dict:
    db = SupabaseRest(settings.supabase_url, settings.supabase_service_role_key)
    results = []
    if task_type in {"full_analysis", "data_refresh", "report_only"}:
        results.append(ingest_market(settings, db, task_slot))
    if task_type == "whale_scan":
        results.append(ingest_whales(settings, db, task_slot))
    elif task_type == "full_analysis":
        if settings.whale_data_gateway_url and settings.whale_data_gateway_token:
            try:
                results.append(ingest_whales(settings, db, task_slot))
            except Exception as exc:
                results.append({"source": "whale_gateway", "status": "failed", "error": f"{type(exc).__name__}: {exc}"[:500]})
        else:
            results.append({"source": "whale_gateway", "status": "skipped", "reason": "WHALE_DATA_GATEWAY_URL/TOKEN not configured"})
        if settings.whale_data_gateway_url and settings.whale_data_gateway_token:
            try:
                results.append(ingest_closed_whales(settings, db, task_slot))
            except Exception as exc:
                results.append({"source": "traderspy_closed_positions", "status": "failed", "error": f"{type(exc).__name__}: {exc}"[:500]})
    return {"task_slot": task_slot, "ingestions": results}
