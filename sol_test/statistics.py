"""Rebuildable statistics derived from the signal ledger."""
from __future__ import annotations
from collections import defaultdict
from typing import Any
from .signals import SignalStatus
from .config import SIGNAL_STATE_DIR
from .storage import write_json_atomic

TERMINAL = {SignalStatus.TP_HIT.value, SignalStatus.SL_HIT.value,
            SignalStatus.ENTRY_EXPIRED.value, SignalStatus.OUTCOME_EXPIRED.value,
            SignalStatus.DATA_UNAVAILABLE.value, SignalStatus.AMBIGUOUS.value}

def calculate_statistics(records: dict[str, dict[str, Any]], plugins: list[Any] | None = None) -> list[dict[str, Any]]:
    groups: dict[tuple[str, str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in records.values():
        key = (record.get("strategy_id", "unknown"), record.get("strategy_version", "unknown"),
               record.get("timeframe", "unknown"), record.get("signal_role", "ENTRY"),
               record.get("direction", "unknown"))
        groups[key].append(record)
    plugin_names: dict[str, str] = {}
    for plugin in plugins or []:
        meta = plugin.metadata
        plugin_names[meta.strategy_id] = meta.name
        for direction in meta.directions:
            groups.setdefault((meta.strategy_id, meta.version, meta.timeframe, "ENTRY", direction), [])
    result: list[dict[str, Any]] = []
    for key, items in sorted(groups.items()):
        strategy_id, version, timeframe, role, direction = key
        total = len(items)
        tp = sum(item.get("status") == SignalStatus.TP_HIT.value for item in items)
        sl = sum(item.get("status") == SignalStatus.SL_HIT.value for item in items)
        entry_expired = sum(item.get("status") == SignalStatus.ENTRY_EXPIRED.value for item in items)
        outcome_expired = sum(item.get("status") == SignalStatus.OUTCOME_EXPIRED.value for item in items)
        ambiguous = sum(item.get("status") == SignalStatus.AMBIGUOUS.value for item in items)
        unavailable = sum(item.get("status") == SignalStatus.DATA_UNAVAILABLE.value for item in items)
        pending = sum(item.get("status") not in TERMINAL for item in items)
        triggered = sum(item.get("entry_timestamp_ms") is not None for item in items)
        resolved = tp + sl
        settled = tp + sl + entry_expired + outcome_expired
        trigger_denominator = triggered + entry_expired
        result.append({
            "strategy_id": strategy_id, "name": plugin_names.get(strategy_id, strategy_id), "version": version, "timeframe": timeframe,
            "role": role, "direction": direction, "signals": total,
            "entry_triggered": triggered,
            "entry_trigger_rate": triggered / trigger_denominator if trigger_denominator else None,
            "tp": tp, "sl": sl, "entry_expired": entry_expired,
            "outcome_expired": outcome_expired, "expired": entry_expired + outcome_expired,
            "ambiguous": ambiguous, "data_unavailable": unavailable, "pending": pending,
            "tp_probability": tp / settled if settled else None,
            "sl_probability": sl / settled if settled else None,
            "expired_probability": (entry_expired + outcome_expired) / settled if settled else None,
            "win_rate": tp / resolved if resolved and role == "ENTRY" else None,
            "resolved": resolved, "settled_sample_denominator": settled,
        })
    return result

def save_statistics(stats: list[dict[str, Any]]) -> None:
    write_json_atomic(SIGNAL_STATE_DIR / "statistics.json", stats)
