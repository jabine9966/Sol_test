"""Stable plugin contract. Strategy plugins are pure signal evaluators.
They may not perform network I/O, file writes, signal monitoring, or settlement. Signal timestamps should represent the close time of the strategy candle; entry trigger prices and TP/SL targets must be included in each emitted signal.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class StrategyMetadata:
    strategy_id: str
    name: str
    version: str
    timeframe: str
    required_indicators: tuple[str, ...] = ()
    required_derivatives: tuple[str, ...] = ()
    directions: tuple[str, ...] = ("LONG", "SHORT")
    enabled: bool = True

@dataclass(frozen=True)
class StrategySignal:
    strategy_id: str
    strategy_version: str
    timeframe: str
    direction: str
    signal_type: str
    signal_timestamp_ms: int
    signal_price: float
    entry_rule: dict[str, Any]
    entry_deadline_ms: int
    take_profit: float
    stop_loss: float
    evaluation_deadline_ms: int
    snapshot: dict[str, Any]
    signal_key: str
    signal_role: str = "ENTRY"

class StrategyPlugin(ABC):
    metadata: StrategyMetadata
    @abstractmethod
    def evaluate(self, market_snapshot: dict[str, Any]) -> list[StrategySignal]:
        """Return zero or more signals from an immutable shared snapshot."""
        raise NotImplementedError
    def monitor_entry(self, signal_record: dict[str, Any], candle: dict[str, Any],
                       candle_history: list[dict[str, Any]], monitor_context: dict[str, Any]) -> tuple[bool, float | None] | None:
        """Optional custom 5m entry evaluator.

        Return (triggered, fill_price), or None if not evaluable. Default price
        entry rules are handled by the core monitor. No API calls are allowed.
        """
        return None
