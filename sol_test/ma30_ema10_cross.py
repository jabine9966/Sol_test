"""MA30/EMA10 crossover strategy shared by 15m and 30m plugins."""
from __future__ import annotations

from typing import Any
from .plugins.base import StrategyMetadata, StrategyPlugin, StrategySignal

TF_MS = {"15m": 15 * 60 * 1000, "30m": 30 * 60 * 1000}


class MA30EMA10CrossPlugin(StrategyPlugin):
    """Signal on confirmed EMA10/MA30 crossover candles.

    EMA10 crossing above MA30 is LONG; crossing below is SHORT.
    Benchmark is the trigger candle high/low midpoint. TP/SL are +1.2%/-2.5%
    for LONG and -1.2%/+2.5% for SHORT. Core ledger enforces the same
    one-hour entry validity and four-hour post-entry evaluation as RSI.
    """

    def __init__(self, timeframe: str) -> None:
        if timeframe not in TF_MS:
            raise ValueError("MA30/EMA10 crossover timeframe must be 15m or 30m")
        self.timeframe = timeframe
        self.metadata = StrategyMetadata(
            strategy_id=f"ma30_ema10_cross_{timeframe}",
            name=f"MA30/EMA10均线交叉策略 ({timeframe})",
            version="1.0.0",
            timeframe=timeframe,
            required_indicators=("MA30", "EMA10"),
            directions=("LONG", "SHORT"),
        )

    def evaluate(self, market_snapshot: dict[str, Any]) -> list[StrategySignal]:
        item = market_snapshot.get("indicator_series", {}).get(self.timeframe, {})
        series, candles = item.get("series", {}), item.get("candles", [])
        ma_values, ema_values = series.get("ma30", []), series.get("ema10", [])
        if not isinstance(ma_values, list) or not isinstance(ema_values, list):
            return []
        n = min(len(ma_values), len(ema_values), len(candles))
        if n < 2:
            return []
        ma_values, ema_values, candles = ma_values[-n:], ema_values[-n:], candles[-n:]
        previous_ma, current_ma = ma_values[-2], ma_values[-1]
        previous_ema, current_ema = ema_values[-2], ema_values[-1]
        candle = candles[-1]
        if any(v is None for v in (previous_ma, current_ma, previous_ema, current_ema)):
            return []
        if not candle.get("confirmed"):
            return []
        pm, cm, pe, ce = map(float, (previous_ma, current_ma, previous_ema, current_ema))
        if pe <= pm and ce > cm:
            direction, signal_type = "LONG", "MA30-EMA10-GOLDEN"
        elif pe >= pm and ce < cm:
            direction, signal_type = "SHORT", "MA30-EMA10-DEATH"
        else:
            return []
        high, low = float(candle["high"]), float(candle["low"])
        if low <= 0 or high < low:
            return []
        benchmark = (high + low) / 2.0
        candle_ts = int(candle["ts"])
        signal_ts = candle_ts + TF_MS[self.timeframe]
        if direction == "LONG":
            tp, sl = benchmark * 1.012, benchmark * 0.975
        else:
            tp, sl = benchmark * 0.988, benchmark * 1.025
        return [StrategySignal(
            strategy_id=self.metadata.strategy_id,
            strategy_version=self.metadata.version,
            timeframe=self.timeframe,
            direction=direction,
            signal_type=signal_type,
            signal_timestamp_ms=signal_ts,
            signal_price=benchmark,
            entry_rule={"type": "price_touch", "trigger_price": benchmark,
                        "benchmark_method": "trigger_candle_high_low_midpoint"},
            entry_deadline_ms=signal_ts + 60 * 60 * 1000,
            take_profit=tp,
            stop_loss=sl,
            evaluation_deadline_ms=signal_ts + 4 * 60 * 60 * 1000,
            snapshot={"ma_period": 30, "ema_period": 10,
                      "ma30_previous": pm, "ma30_current": cm,
                      "ema10_previous": pe, "ema10_current": ce,
                      "trigger_candle_ts": candle_ts, "trigger_candle_high": high,
                      "trigger_candle_low": low, "benchmark_price": benchmark},
            signal_key=f"{signal_type}:{signal_ts}",
        )]


def create_plugin(timeframe: str) -> MA30EMA10CrossPlugin:
    return MA30EMA10CrossPlugin(timeframe)
