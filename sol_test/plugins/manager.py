"""Strategy plugin manager and isolated loading/evaluation."""
from __future__ import annotations
import importlib.util
import sys
from pathlib import Path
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
            raise ValueError("Directions must be LONG and/or SHORT")
        self._plugins[metadata.strategy_id] = plugin

    def unregister(self, strategy_id: str) -> None:
        self._plugins.pop(strategy_id, None)

    def list_enabled(self) -> list[StrategyPlugin]:
        return [plugin for plugin in self._plugins.values() if plugin.metadata.enabled]

    def load_from_directory(self, directory: Path) -> list[dict[str, str]]:
        """Load modules ending *_strategy.py, each exposing create_plugin()."""
        errors: list[dict[str, str]] = []
        directory.mkdir(parents=True, exist_ok=True)
        for path in sorted(directory.glob("*_strategy.py")):
            try:
                module_name = f"sol_test_strategy_{path.stem}"
                spec = importlib.util.spec_from_file_location(module_name, path)
                if spec is None or spec.loader is None:
                    raise ImportError("Could not create module loader")
                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)
                factory = getattr(module, "create_plugin", None)
                if not callable(factory):
                    raise AttributeError("Strategy module must expose create_plugin()")
                self.register(factory())
            except Exception as exc:
                errors.append({"file": path.name, "error": f"{type(exc).__name__}: {exc}"})
        return errors

    def entry_monitor_evaluators(self) -> dict[str, Any]:
        return {plugin.metadata.strategy_id: plugin.monitor_entry
                for plugin in self.list_enabled() if callable(plugin.monitor_entry)}

    def scan(self, shared_snapshot: dict[str, Any]) -> tuple[list[StrategySignal], list[dict[str, str]]]:
        """Scan each plugin against one shared snapshot; isolate exceptions."""
        signals: list[StrategySignal] = []
        errors: list[dict[str, str]] = []
        for plugin in self.list_enabled():
            meta = plugin.metadata
            try:
                outputs = plugin.evaluate(shared_snapshot)
                for signal in outputs:
                    if signal.strategy_id != meta.strategy_id or signal.strategy_version != meta.version:
                        raise ValueError("Signal metadata differs from plugin metadata")
                    if signal.timeframe != meta.timeframe or signal.direction not in meta.directions:
                        raise ValueError("Signal timeframe/direction outside plugin metadata")
                    signals.append(signal)
            except Exception as exc:
                errors.append({"strategy_id": meta.strategy_id, "error": f"{type(exc).__name__}: {exc}"})
        return signals, errors
