"""Pure decision and risk functions for normalized Binance SOLUSDT snapshots.

No network access, plugin calls, persistence, scheduler, or order placement.
All timestamps are Unix milliseconds. Inputs must be normalized by adapters.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_DOWN
from typing import Any, Mapping

WEIGHTS = {
    "higher_timeframe_trend_4h_1h": 25,
    "entry_structure_30m_15m": 25,
    "derivatives_oi_taker_funding": 20,
    "smart_money_top_traders": 15,
    "traderspy_signal_and_history": 15,
}

EXPECTED_CONTRACT = {
    "symbol": "SOLUSDT",
    "contractType": "PERPETUAL",
    "status": "TRADING",
    "baseAsset": "SOL",
    "quoteAsset": "USDT",
    "marginAsset": "USDT",
}


def score_direction(parts: Mapping[str, float]) -> float:
    """Validate and sum one direction's five weighted score components."""
    if set(parts) != set(WEIGHTS):
        raise ValueError("All five scoring dimensions must be supplied exactly once.")
    total = 0.0
    for key, value in parts.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} must be numeric.")
        if not 0 <= value <= WEIGHTS[key]:
            raise ValueError(f"{key} must be between 0 and {WEIGHTS[key]}.")
        total += float(value)
    return round(total, 2)


def validate_contract(contract: Mapping[str, Any]) -> list[str]:
    return [
        f"{key}: expected {expected!r}, got {contract.get(key)!r}"
        for key, expected in EXPECTED_CONTRACT.items()
        if contract.get(key) != expected
    ]


def validate_freshness(now_ms: int, ticker_time_ms: int | None,
                       orderbook_event_time_ms: int | None,
                       max_age_ms: int = 5_000) -> list[str]:
    errors = []
    for label, timestamp in (
        ("ticker", ticker_time_ms),
        ("orderbook", orderbook_event_time_ms),
    ):
        if timestamp is None:
            errors.append(f"{label}_timestamp_missing")
            continue
        age = now_ms - int(timestamp)
        if age < 0 or age > max_age_ms:
            errors.append(f"{label}_stale_or_future_timestamp:age_ms={age}")
    return errors


def filter_closed_klines(rows: list[list[Any]], now_ms: int) -> list[list[Any]]:
    """Binance kline rows use closeTime at index 6; open candles are excluded."""
    closed = [row for row in rows if len(row) >= 7 and int(row[6]) < now_ms]
    closed.sort(key=lambda row: int(row[0]))
    return closed


def validate_kline_sequence(rows: list[list[Any]], interval_ms: int) -> list[str]:
    errors = []
    seen = set()
    ordered = sorted(rows, key=lambda row: int(row[0]))
    for row in ordered:
        open_time = int(row[0])
        if open_time in seen:
            errors.append(f"duplicate_kline_open_time:{open_time}")
        seen.add(open_time)
    for left, right in zip(ordered, ordered[1:]):
        delta = int(right[0]) - int(left[0])
        if delta != interval_ms:
            errors.append(f"kline_gap_or_overlap:{delta}_expected:{interval_ms}")
            break
    return errors


def validate_traderspy_alignment(binance_closed: Mapping[str, list[list[Any]]],
                                 traderspy_timeframes: Mapping[str, Mapping[str, Any]]) -> list[str]:
    errors = []
    for interval in ("4h", "1h", "15m"):
        bars = binance_closed.get(interval, [])
        ts = traderspy_timeframes.get(interval)
        if not bars or ts is None:
            errors.append(f"{interval}_alignment_data_missing")
            continue
        binance_open = int(bars[-1][0])
        ts_open = int(ts.get("lastCandleOpenTime", -1))
        if binance_open != ts_open:
            errors.append(f"{interval}_candle_open_time_mismatch")
        try:
            binance_close = Decimal(str(bars[-1][4]))
            ts_price = Decimal(str(ts["price"]))
            if binance_close != ts_price:
                errors.append(f"{interval}_last_closed_price_mismatch")
        except (KeyError, ValueError, TypeError):
            errors.append(f"{interval}_price_unavailable")
    return errors


def validate_source_labels(derivatives: Mapping[str, Any],
                           positions: list[Mapping[str, Any]]) -> list[str]:
    errors = []
    if derivatives.get("source") != "binance_futures":
        errors.append("traderspy_derivatives_source_not_binance_futures")
    if any(position.get("source") != "binance" for position in positions):
        errors.append("smart_money_position_source_not_binance")
    return errors


def calculate_position(*, entry: float, stop: float, target: float, side: str,
                       risk_budget_usdt: float = 10.0,
                       leverage: float = 1.0,
                       max_leverage: float = 10.0,
                       fee_pct_per_side: float = 0.05,
                       slippage_pct_per_side: float = 0.03,
                       quantity_step: float = 0.01) -> dict[str, float | bool]:
    """Size a linear USDT contract; fee and slippage reserves apply on entry+exit."""
    entry_d, stop_d, target_d = map(Decimal, map(str, (entry, stop, target)))
    risk_d, lev_d = Decimal(str(risk_budget_usdt)), Decimal(str(leverage))
    fee_d = Decimal(str(fee_pct_per_side)) / Decimal("100")
    slip_d = Decimal(str(slippage_pct_per_side)) / Decimal("100")
    step_d = Decimal(str(quantity_step))

    if side not in ("long", "short"):
        raise ValueError("side must be 'long' or 'short'.")
    if min(entry_d, stop_d, target_d, risk_d, lev_d, step_d) <= 0:
        raise ValueError("Prices, risk, leverage, and quantity step must be positive.")
    if fee_d < 0 or slip_d < 0:
        raise ValueError("Fee and slippage assumptions cannot be negative.")
    if lev_d > Decimal(str(max_leverage)):
        raise ValueError("Leverage exceeds configured maximum.")
    if side == "long" and not stop_d < entry_d < target_d:
        raise ValueError("Long plan requires stop < entry < target.")
    if side == "short" and not target_d < entry_d < stop_d:
        raise ValueError("Short plan requires target < entry < stop.")

    friction_rate = fee_d + slip_d
    risk_per_unit = abs(entry_d - stop_d) + (entry_d + stop_d) * friction_rate
    raw_qty = risk_d / risk_per_unit
    qty = (raw_qty / step_d).to_integral_value(rounding=ROUND_DOWN) * step_d
    actual_risk = qty * risk_per_unit
    reward_per_unit = abs(target_d - entry_d) - (entry_d + target_d) * friction_rate
    net_reward = qty * reward_per_unit
    net_rr = net_reward / actual_risk if actual_risk > 0 else Decimal("0")
    notional = qty * entry_d
    margin = notional / lev_d

    return {
        "quantity": float(qty),
        "notional_usdt": float(notional),
        "estimated_initial_margin_usdt": float(margin),
        "risk_including_fees_and_slippage_usdt": float(actual_risk),
        "net_reward_after_fees_and_slippage_usdt": float(net_reward),
        "net_reward_risk_ratio": float(net_rr),
        "leverage": float(lev_d),
        "risk_within_budget": actual_risk <= risk_d,
        "leverage_within_limit": lev_d <= Decimal(str(max_leverage)),
    }


def hard_vetoes(state: Mapping[str, bool]) -> list[str]:
    """Missing checks fail closed: every required field must explicitly be True."""
    required = {
        "market_data_fresh": "stale_or_abnormal_primary_market_data",
        "contract_identity_verified": "contract_identity_unverified",
        "critical_candles_closed": "critical_candle_not_closed",
        "entry_trigger_confirmed": "entry_trigger_not_confirmed",
        "structure_valid": "trade_structure_invalidated",
        "risk_within_budget": "total_risk_exceeds_10_usdt",
        "leverage_within_limit": "leverage_exceeds_10x",
        "net_rr_at_least_1_5": "net_reward_risk_below_1_5",
        "liquidation_safety_verified": "liquidation_safety_unverified_or_insufficient",
        "risk_calculation_complete": "critical_risk_calculation_incomplete",
        "conflict_resolved": "unresolved_material_direction_conflict",
    }
    return [reason for field, reason in required.items() if state.get(field) is not True]


def final_decision(long_score: float, short_score: float,
                   long_vetoes: list[str], short_vetoes: list[str]) -> str:
    """Only one direction may pass; simultaneous candidates default to WAIT."""
    long_ok = not long_vetoes and long_score >= 70
    short_ok = not short_vetoes and short_score >= 70
    if long_ok and not short_ok:
        return "LONG"
    if short_ok and not long_ok:
        return "SHORT"
    return "WAIT"
