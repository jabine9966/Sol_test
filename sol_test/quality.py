import math

from .config import TFS

INTERVAL_MS = {
    "5m": 5 * 60_000,
    "15m": 15 * 60_000,
    "30m": 30 * 60_000,
    "1H": 60 * 60_000,
    "2H": 2 * 60 * 60_000,
    "4H": 4 * 60 * 60_000,
}


class DataQualityError(RuntimeError):
    pass


def _number(value, label):
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise DataQualityError(f"{label}: missing or non-numeric")
    if not math.isfinite(result):
        raise DataQualityError(f"{label}: non-finite value")
    return result


def _timestamp_ms(value, label):
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise DataQualityError(f"{label}: missing or invalid timestamp")
    if result <= 0:
        raise DataQualityError(f"{label}: invalid timestamp")
    return result


def _check_candles(tf, candles, now_ms, minimum=70):
    interval = INTERVAL_MS[tf]
    confirmed = [c for c in candles if c.confirm]
    if len(confirmed) < minimum:
        raise DataQualityError(f"{tf}: only {len(confirmed)} confirmed candles; need {minimum}")

    timestamps = []
    for index, candle in enumerate(confirmed):
        ts = _timestamp_ms(candle.ts, f"{tf}[{index}].ts")
        if ts % interval:
            raise DataQualityError(f"{tf}: candle timestamp is not aligned to interval")
        values = {
            "open": _number(candle.open, f"{tf}[{index}].open"),
            "high": _number(candle.high, f"{tf}[{index}].high"),
            "low": _number(candle.low, f"{tf}[{index}].low"),
            "close": _number(candle.close, f"{tf}[{index}].close"),
            "volume": _number(candle.volume, f"{tf}[{index}].volume"),
            "volume_ccy": _number(candle.volume_ccy, f"{tf}[{index}].volume_ccy"),
        }
        if values["high"] < max(values["open"], values["close"], values["low"]):
            raise DataQualityError(f"{tf}: high is below another OHLC value")
        if values["low"] > min(values["open"], values["close"], values["high"]):
            raise DataQualityError(f"{tf}: low is above another OHLC value")
        if values["volume"] < 0 or values["volume_ccy"] < 0:
            raise DataQualityError(f"{tf}: negative volume")
        timestamps.append(ts)

    if timestamps != sorted(timestamps):
        raise DataQualityError(f"{tf}: candles are not chronological")
    if len(set(timestamps)) != len(timestamps):
        raise DataQualityError(f"{tf}: duplicate candle timestamps")

    # Confirmed bars should form a continuous series; do not silently bridge gaps.
    for previous, current in zip(timestamps, timestamps[1:]):
        if current - previous != interval:
            raise DataQualityError(f"{tf}: candle gap detected ({previous} -> {current})")

    latest_age = now_ms - timestamps[-1]
    if latest_age < 0 or latest_age > interval * 2:
        raise DataQualityError(f"{tf}: latest confirmed candle is stale or in the future")

    return {"confirmed": len(confirmed), "latest_ts": timestamps[-1], "gap_count": 0}


def _first_timestamp(rows, keys, label):
    if not rows:
        raise DataQualityError(f"{label}: empty response")
    row = rows[0]
    for key in keys:
        if isinstance(row, dict) and row.get(key) not in (None, ""):
            return _timestamp_ms(row[key], f"{label}.{key}")
        if isinstance(row, (list, tuple)) and key.isdigit() and len(row) > int(key):
            return _timestamp_ms(row[int(key)], f"{label}[{key}]")
    return None


def validate_market_data(candles_by_tf, derivatives, now_ms):
    report = {"ok": False, "candles": {}, "derivatives": {}}
    missing_tfs = [tf for tf in TFS if tf not in candles_by_tf]
    if missing_tfs:
        raise DataQualityError(f"missing candle timeframes: {', '.join(missing_tfs)}")

    for tf in TFS:
        report["candles"][tf] = _check_candles(tf, candles_by_tf[tf], now_ms)

    required = ("open_interest", "funding", "mark", "book", "taker", "ratio", "ticker")
    for key in required:
        rows = derivatives.get(key)
        if not rows:
            raise DataQualityError(f"{key}: empty derivative feed")

    oi = derivatives["open_interest"][0]
    _number(oi.get("oi"), "open_interest.oi")
    oi_ts = _first_timestamp(derivatives["open_interest"], ("ts",), "open_interest")
    if oi_ts is None or now_ms - oi_ts > 15 * 60_000 or oi_ts > now_ms + 60_000:
        raise DataQualityError("open_interest: stale or future timestamp")
    report["derivatives"]["open_interest"] = {"ts": oi_ts}

    funding = derivatives["funding"][0]
    _number(funding.get("fundingRate"), "funding.fundingRate")
    funding_ts = _first_timestamp(derivatives["funding"], ("fundingTime", "ts"), "funding")
    if funding_ts is not None and (funding_ts > now_ms + 24 * 60 * 60_000 or now_ms - funding_ts > 24 * 60 * 60_000):
        raise DataQualityError("funding: timestamp outside 24-hour tolerance")
    report["derivatives"]["funding"] = {"ts": funding_ts}

    mark = derivatives["mark"][0]
    _number(mark.get("markPx"), "mark.markPx")
    mark_ts = _first_timestamp(derivatives["mark"], ("ts",), "mark")
    if mark_ts is None or now_ms - mark_ts > 5 * 60_000 or mark_ts > now_ms + 60_000:
        raise DataQualityError("mark: stale or future timestamp")
    report["derivatives"]["mark"] = {"ts": mark_ts}

    book = derivatives["book"][0]
    book_ts = _first_timestamp(derivatives["book"], ("ts",), "book")
    if book_ts is None or now_ms - book_ts > 2 * 60_000 or book_ts > now_ms + 60_000:
        raise DataQualityError("order_book: stale or future timestamp")
    if not book.get("bids") or not book.get("asks"):
        raise DataQualityError("order_book: bids or asks are empty")
    for side in ("bids", "asks"):
        for level in book[side][:5]:
            if len(level) < 2 or _number(level[0], f"order_book.{side}.price") <= 0 or _number(level[1], f"order_book.{side}.size") <= 0:
                raise DataQualityError(f"order_book: invalid {side} level")
    report["derivatives"]["order_book"] = {"ts": book_ts}

    taker = derivatives["taker"][0]
    if len(taker) < 3:
        raise DataQualityError("taker: unexpected response shape")
    taker_ts = _timestamp_ms(taker[0], "taker.ts")
    _number(taker[1], "taker.sell_volume")
    _number(taker[2], "taker.buy_volume")
    if now_ms - taker_ts > 15 * 60_000 or taker_ts > now_ms + 60_000:
        raise DataQualityError("taker: stale or future timestamp")
    report["derivatives"]["taker"] = {"ts": taker_ts}

    ratio = derivatives["ratio"][0]
    if len(ratio) < 2:
        raise DataQualityError("long_short_ratio: unexpected response shape")
    ratio_ts = _timestamp_ms(ratio[0], "ratio.ts")
    ratio_value = _number(ratio[1], "ratio.value")
    if ratio_value <= 0 or now_ms - ratio_ts > 30 * 60_000 or ratio_ts > now_ms + 60_000:
        raise DataQualityError("long_short_ratio: invalid value or stale timestamp")
    report["derivatives"]["long_short_ratio"] = {"ts": ratio_ts}

    ticker = derivatives["ticker"][0]
    _number(ticker.get("last"), "ticker.last")
    ticker_ts = _first_timestamp(derivatives["ticker"], ("ts",), "ticker")
    if ticker_ts is None or now_ms - ticker_ts > 2 * 60_000 or ticker_ts > now_ms + 60_000:
        raise DataQualityError("ticker: stale or future timestamp")
    report["derivatives"]["ticker"] = {"ts": ticker_ts}

    report["ok"] = True
    report["message"] = "All candle and derivative quality gates passed"
    return report
