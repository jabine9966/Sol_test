from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .binance import BinanceOptionsClient
from .config import Settings
from .quality import valid_order_book
from .storage import Store


def _utc_ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def run_once(settings: Settings) -> dict[str, Any]:
    """Manual event-triggered run: snapshot now, backfill only documented historical feeds."""
    store = Store(settings.database_path)
    client = BinanceOptionsClient(
        settings.base_url, settings.timeout_seconds, settings.max_retries,
        settings.min_request_interval_seconds, settings.api_key,
    )
    run_id = store.start_run()
    errors: list[str] = []
    captured_books = 0
    historical_rows = 0
    try:
        info = client.exchange_info()
        store.save_raw(run_id, "exchange_info", info, "/eapi/v1/exchangeInfo")
        symbols = [
            item for item in info.get("optionSymbols", [])
            if item.get("underlying") == "SOLUSDT" and item.get("status") == "TRADING"
        ]
        symbols.sort(key=lambda x: (x.get("expiryDate", 0), float(x.get("strikePrice", 0))))
        symbols = symbols[: settings.max_symbols_per_run]

        index = client.index_price("SOLUSDT")
        store.save_raw(run_id, "index_price_snapshot", index, "/eapi/v1/index",
                       event_time_ms=index.get("time"))

        marks = client.mark_prices()
        mark_list = marks if isinstance(marks, list) else [marks]
        for mark in mark_list:
            symbol = mark.get("symbol")
            if symbol and symbol.startswith("SOL-"):
                store.save_raw(run_id, "mark_price_snapshot", mark, "/eapi/v1/mark", symbol)

        # Persist the complete current contract universe as observed data.
        store.save_raw(run_id, "sol_option_symbols", symbols, "/eapi/v1/exchangeInfo")

        for item in symbols:
            symbol = item["symbol"]
            try:
                book = client.order_book(symbol, settings.order_book_depth)
                store.save_book(run_id, symbol, book)
                if valid_order_book(book):
                    captured_books += 1
                else:
                    store.save_gap(run_id, "orderbook_snapshot",
                                   "实时盘口缺少有效双边报价或报价交叉", symbol)
            except Exception as exc:  # one bad symbol must not abort all collection
                errors.append(f"{symbol}: {exc}")
                store.save_gap(run_id, "orderbook_snapshot", str(exc), symbol)

        # Historical backfill is limited to endpoints that actually return history.
        previous_start = store.latest_run_started_ms()
        now_ms = _utc_ms(datetime.now(timezone.utc))
        if previous_start is None:
            # First run seeds historical candles only; it does not invent historical books.
            previous_start = now_ms - settings.initial_backfill_hours * 60 * 60 * 1000
        if previous_start is not None and previous_start < now_ms:
            for item in symbols:
                symbol = item["symbol"]
                try:
                    cursor_ms = previous_start
                    symbol_rows = 0
                    while cursor_ms < now_ms:
                        rows = client.option_klines(
                            symbol, "1m", cursor_ms, now_ms, limit=1500
                        )
                        if not rows:
                            break
                        store.save_raw(run_id, "historical_option_klines", rows,
                                       "/eapi/v1/klines", symbol)
                        symbol_rows += len(rows)
                        last_open_ms = int(rows[-1][0])
                        next_cursor = last_open_ms + 60_000
                        if next_cursor <= cursor_ms:
                            raise RuntimeError("历史K线分页游标未向前推进")
                        cursor_ms = next_cursor
                        if len(rows) < 1500:
                            break
                    historical_rows += symbol_rows
                    if symbol_rows == 0:
                        store.save_gap(run_id, "historical_option_klines",
                                       "Binance历史K线接口未返回该区间数据", symbol,
                                       previous_start, now_ms)
                except Exception as exc:
                    errors.append(f"historical klines {symbol}: {exc}")
                    store.save_gap(run_id, "historical_option_klines", str(exc),
                                   symbol, previous_start, now_ms)

        # The exchange does not expose a historical order-book endpoint here.
        # Never fabricate historical depth from mark prices, trades, or candles.
        store.save_gap(
            run_id, "historical_orderbook",
            "Binance公开期权REST接口未提供该时间段历史盘口快照；只能使用本系统此前保存的真实盘口快照",
            start_ms=previous_start, end_ms=now_ms,
        )

        status = "PARTIAL" if errors else "SUCCESS"
        note = f"books={captured_books}; historical_kline_rows={historical_rows}; errors={len(errors)}"
        store.finish_run(run_id, status, note)
        return {
            "run_id": run_id, "status": status, "symbols": len(symbols),
            "valid_order_books": captured_books, "historical_kline_rows": historical_rows,
            "errors": errors, "note": note,
        }
    except Exception as exc:
        store.finish_run(run_id, "FAILED", str(exc))
        raise
    finally:
        client.close()
        store.close()
