"""RSI trend-following strategy implementation shared by 15m and 30m plugins."""
from __future__ import annotations

from typing import Any
from .plugins.base import StrategyMetadata, StrategyPlugin, StrategySignal

RSI_PERIOD = 14
LEVELS = (
    ("RSI-L50", "LONG", 50.0, "up"),
    ("RSI-L70", "LONG", 70.0, "up"),
    ("RSI-S50", "SHORT", 50.0, "down"),
    ("RSI-S30", "SHORT", 30.0, "down"),
)
TF_MS = {"15m": 15 * 60 * 1000, "30m": 30 * 60 * 1000}


class RSITrendPlugin(StrategyPlugin):
    """Emit independent signals when confirmed RSI(14) crosses one of four levels.

    Signal benchmark = midpoint of the trigger candle's high/low.
    TP/SL offsets: TP 1.2%, SL 2.5%, direction-adjusted.
    """

    def __init__(self, timeframe: str) -> None:
        if timeframe not in TF_MS:
            raise ValueError("RSI trend strategy timeframe must be 15m or 30m")
        self.timeframe = timeframe
        self.metadata = StrategyMetadata(
            strategy_id=f"rsi_trend_{timeframe}",
            name=f"RSI趋势跟踪策略 ({timeframe})",
            version="1.0.0",
            timeframe=timeframe,
            required_indicators=("RSI14",),
            directions=("LONG", "SHORT"),
        )

    def evaluate(self, market_snapshot: dict[str, Any]) -> list[StrategySignal]:
        indicator_snapshot = market_snapshot.get("indicator_series", {}).get(self.timeframe, {})
        series = indicator_snapshot.get("series", {})
        rsi_values = series.get("rsi14", [])
        candles = indicator_snapshot.get("candles", [])
        if not isinstance(rsi_values, list) or len(rsi_values) < 2 or len(candles) < 2:
            return []
        # Align the series and candle history conservatively; only confirmed bars.
        n = min(len(rsi_values), len(candles))
        rsi_values, candles = rsi_values[-n:], candles[-n:]
        previous_rsi, current_rsi = rsi_values[-2], rsi_values[-1]
        trigger_candle = candles[-1]
        if previous_rsi is None or current_rsi is None or not trigger_candle.get("confirmed"):
            return []
        prev, current = float(previous_rsi), float(current_rsi)
        high, low = float(trigger_candle["high"]), float(trigger_candle["low"])
        if high < low or low <= 0:
            return []
        benchmark = (high + low) / 2.0
        candle_open_ts = int(trigger_candle["ts"])
        signal_ts = candle_open_ts + TF_MS[self.timeframe]
        outputs: list[StrategySignal] = []
        for signal_type, direction, level, cross in LEVELS:
            crossed = (prev <= level and current > level) if cross == "up" else (prev >= level and current < level)
            if not crossed:
                continue
            if direction == "LONG":
                tp, sl = benchmark * 1.012, benchmark * 0.975
            else:
                tp, sl = benchmark * 0.988, benchmark * 1.025
            outputs.append(StrategySignal(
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
                snapshot={"rsi_period": RSI_PERIOD, "rsi_previous": prev,
                          "rsi_current": current, "cross_level": level,
                          "trigger_candle_ts": candle_open_ts,
                          "trigger_candle_high": high, "trigger_candle_low": low,
                          "benchmark_price": benchmark},
                signal_key=f"{signal_type}:{signal_ts}",
            ))
        return outputs


def create_plugin(timeframe: str) -> RSITrendPlugin:
    return RSITrendPlugin(timeframe)
