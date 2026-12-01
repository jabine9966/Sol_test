"""Plugin manager: strategy evaluation isolated from network and persistence."""
from __future__ import annotations
from typing import Any
from .base import StrategyPlugin, StrategySignal

class PluginManager:
    def __init__(self) -> None:
        self._plugins: dict[str, StrategyPlugin] = {}

    def register(self, plugin: StrategyPlugin) -> None:
        metadata = plugin.metadata
        if metadata.strategy_id in self._plugins:
            raise ValueError(f"Duplicate strategy ID: {metadata.strategy_id}")
        if metadata.timeframe not in {"15m", "30m"}:
            raise ValueError("Strategy timeframe must be 15m or 30m")
        if not set(metadata.directions).issubset({"LONG", "SHORT"}):
            raise ValueError("Direction configuration must use LONG/SHORT")
        self._plugins[metadata.strategy_id] = plugin

    def unregister(self, strategy_id: str) -> None:
        self._plugins.pop(strategy_id, None)

    def list_enabled(self) -> list[StrategyPlugin]:
        return [p for p in self._plugins.values() if p.metadata.enabled]

    def scan(self, shared_snapshot: dict[str, Any]) -> tuple[list[StrategySignal], list[dict[str, str]]]:
        """Scan plugins against one immutable-by-convention snapshot.

        Plugin errors are isolated; one plugin cannot interrupt other strategy
        evaluations. No plugin may issue exchange requests or modify the snapshot.
        """
        signals: list[StrategySignal] = []
        errors: list[dict[str, str]] = []
        for plugin in self.list_enabled():
            meta = plugin.metadata
            try:
                result = plugin.evaluate(shared_snapshot)
                for signal in result:
                    if signal.strategy_id != meta.strategy_id or signal.strategy_version != meta.version:
                        raise ValueError("Signal metadata does not match plugin registration")
                    if signal.timeframe != meta.timeframe or signal.direction not in meta.directions:
                        raise ValueError("Signal timeframe/direction is outside plugin metadata")
                    signals.append(signal)
            except Exception as exc:
                errors.append({"strategy_id": meta.strategy_id, "error": f"{type(exc).__name__}: {exc}"})
        return signals, errors
