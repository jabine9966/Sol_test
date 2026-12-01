"""Signal lifecycle primitives and append-only event log.

Entry signals expire after one hour. Once entry is triggered, TP/SL monitoring
runs for four hours. Independent TP or SL signals have a four-hour validity.
Expiry is a separate outcome and not a win/loss. Strategy and direction
namespaces are isolated.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from enum import Enum
from typing import Any
import time
import json
import hashlib
from .config import SIGNAL_STATE_DIR
from .storage import ensure_dirs, write_json_atomic
from .plugins.base import StrategySignal

ENTRY_VALIDITY_MS = 60 * 60 * 1000
TP_SL_VALIDITY_MS = 4 * 60 * 60 * 1000

class SignalStatus(str, Enum):
    CREATED = "CREATED"
    WAITING_ENTRY = "WAITING_ENTRY"
    ENTRY_TRIGGERED = "ENTRY_TRIGGERED"
    IN_POSITION = "IN_POSITION"
    TP_HIT = "TP_HIT"
    SL_HIT = "SL_HIT"
    ENTRY_EXPIRED = "ENTRY_EXPIRED"
    OUTCOME_EXPIRED = "OUTCOME_EXPIRED"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    AMBIGUOUS = "AMBIGUOUS"

@dataclass
class SignalRecord:
    signal_id: str
    strategy_id: str
    strategy_version: str
    timeframe: str
    direction: str
    signal_type: str
    signal_role: str
    signal_timestamp_ms: int
    signal_price: float
    entry_rule: dict[str, Any]
    entry_deadline_ms: int
    take_profit: float
    stop_loss: float
    evaluation_deadline_ms: int | None
    snapshot: dict[str, Any]
    dedupe_key: str
    dedupe_until_ms: int
    status: str = SignalStatus.WAITING_ENTRY.value
    entry_timestamp_ms: int | None = None
    entry_price: float | None = None
    outcome_timestamp_ms: int | None = None
    outcome_price: float | None = None
    outcome: str | None = None
    last_monitor_ts: int | None = None

class SignalLedger:
    """JSON signal ledger and append-only event log; local MVP persistence."""
    def __init__(self) -> None:
        ensure_dirs()
        self.records_path = SIGNAL_STATE_DIR / "signal_ledger.json"
        self.events_path = SIGNAL_STATE_DIR / "signal_events.jsonl"
        self.records: dict[str, dict[str, Any]] = self._load()

    def _load(self) -> dict[str, dict[str, Any]]:
        try:
            with self.records_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return {}

    def save(self) -> None:
        write_json_atomic(self.records_path, self.records)

    def append_event(self, event: dict[str, Any]) -> None:
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    @staticmethod
    def _dedupe_duration(role: str) -> int:
        return ENTRY_VALIDITY_MS if role.upper() == "ENTRY" else TP_SL_VALIDITY_MS

    def register(self, signal: StrategySignal) -> tuple[bool, str]:
        role = signal.signal_role.upper()
        if role not in {"ENTRY", "TP", "SL"}:
            return False, "unsupported_signal_role"
        if signal.direction.upper() not in {"LONG", "SHORT"}:
            return False, "unsupported_direction"
        if signal.timeframe not in {"15m", "30m"}:
            return False, "unsupported_strategy_timeframe"
        try:
            signal_price = float(signal.signal_price)
            tp_price = float(signal.take_profit)
            sl_price = float(signal.stop_loss)
            entry_rule = dict(signal.entry_rule or {})
            rule_type = entry_rule.get("type", "price_touch")
            raw_trigger = entry_rule.get("trigger_price")
            if raw_trigger is None:
                raw_trigger = signal_price if role == "ENTRY" else (tp_price if role == "TP" else sl_price)
            trigger_price = float(raw_trigger)
            entry_rule.setdefault("trigger_price", trigger_price)
            if min(signal_price, tp_price, sl_price, trigger_price) <= 0:
                return False, "non_positive_price"
            if role == "ENTRY":
                if rule_type not in {"price_touch", "close_above", "close_below"}:
                    return False, "unsupported_entry_rule"
                if signal.direction.upper() == "LONG" and not (tp_price > trigger_price > sl_price):
                    return False, "invalid_long_tp_sl"
                if signal.direction.upper() == "SHORT" and not (tp_price < trigger_price < sl_price):
                    return False, "invalid_short_tp_sl"
            else:
                role_target = entry_rule.get("trigger_price")
                if role_target is None:
                    role_target = tp_price if role == "TP" else sl_price
                if float(role_target) <= 0:
                    return False, "invalid_role_trigger_price"
        except (TypeError, ValueError, AttributeError):
            return False, "invalid_signal_price_or_rule"
        # Core fixes validity horizons so plugins cannot accidentally alter them.
        signal_deadline = signal.signal_timestamp_ms + self._dedupe_duration(role)
        dedupe_until = signal_deadline
        namespace = "|".join((signal.strategy_id, signal.strategy_version, signal.timeframe,
                             role, signal.signal_type, signal.direction.upper(), signal.signal_key))
        for item in self.records.values():
            if item.get("dedupe_key") == namespace and signal.signal_timestamp_ms <= int(item.get("dedupe_until_ms", 0)):
                return False, "duplicate_within_signal_validity"
        unique_hash = hashlib.sha256(namespace.encode("utf-8")).hexdigest()[:10]
        signal_id = f"{signal.strategy_id}-{signal.signal_timestamp_ms}-{signal.direction.upper()}-{unique_hash}"
        record = SignalRecord(
            signal_id=signal_id, strategy_id=signal.strategy_id,
            strategy_version=signal.strategy_version, timeframe=signal.timeframe,
            direction=signal.direction.upper(), signal_type=signal.signal_type, signal_role=role,
            signal_timestamp_ms=signal.signal_timestamp_ms, signal_price=signal.signal_price,
            entry_rule=entry_rule, entry_deadline_ms=signal_deadline,
            take_profit=signal.take_profit, stop_loss=signal.stop_loss,
            evaluation_deadline_ms=None if role == "ENTRY" else signal_deadline,
            snapshot=signal.snapshot, dedupe_key=namespace, dedupe_until_ms=dedupe_until)
        if record.signal_id in self.records:
            return False, "duplicate_signal_id"
        self.records[record.signal_id] = asdict(record)
        self.save()
        self.append_event({"event": "SIGNAL_REGISTERED", "signal_id": record.signal_id,
                          "timestamp_ms": int(time.time() * 1000), "status": record.status,
                          "strategy_id": record.strategy_id, "direction": record.direction,
                          "signal_role": role})
        return True, record.signal_id
