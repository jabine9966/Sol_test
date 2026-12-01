"""Signal lifecycle primitives and append-only event log.

Entry signal validity is one hour. TP/SL signal observation windows are four
hours. Expiry is a separate outcome and must not be counted as a win/loss.
Each strategy/direction retains its own records and duplicate-key namespace.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from enum import Enum
from typing import Any
import time
import json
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
    EXPIRED = "EXPIRED"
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
    signal_timestamp_ms: int
    signal_price: float
    entry_rule: dict[str, Any]
    entry_deadline_ms: int
    take_profit: float
    stop_loss: float
    evaluation_deadline_ms: int
    snapshot: dict[str, Any]
    dedupe_key: str
    dedupe_until_ms: int
    status: str = SignalStatus.WAITING_ENTRY.value
    entry_timestamp_ms: int | None = None
    entry_price: float | None = None
    outcome_timestamp_ms: int | None = None
    outcome_price: float | None = None
    outcome: str | None = None

class SignalLedger:
    """JSON state ledger plus append-only event file; suitable for local MVP."""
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
    def _dedupe_duration(signal_type: str) -> int:
        normalized = signal_type.upper()
        return ENTRY_VALIDITY_MS if "ENTRY" in normalized or "SIGNAL" in normalized else TP_SL_VALIDITY_MS

    def register(self, signal: StrategySignal) -> tuple[bool, str]:
        # Strategy, version, timeframe, signal class, direction and key isolate duplicates.
        namespace = "|".join((signal.strategy_id, signal.strategy_version, signal.timeframe,
                             signal.signal_type, signal.direction, signal.signal_key))
        dedupe_until = signal.signal_timestamp_ms + self._dedupe_duration(signal.signal_type)
        for item in self.records.values():
            if item.get("dedupe_key") == namespace and signal.signal_timestamp_ms <= int(item.get("dedupe_until_ms", 0)):
                return False, "duplicate_within_signal_validity"
        record = SignalRecord(
            signal_id=f"{signal.strategy_id}-{signal.signal_timestamp_ms}-{signal.direction}-{signal.signal_key}",
            strategy_id=signal.strategy_id, strategy_version=signal.strategy_version,
            timeframe=signal.timeframe, direction=signal.direction, signal_type=signal.signal_type,
            signal_timestamp_ms=signal.signal_timestamp_ms, signal_price=signal.signal_price,
            entry_rule=signal.entry_rule, entry_deadline_ms=signal.entry_deadline_ms,
            take_profit=signal.take_profit, stop_loss=signal.stop_loss,
            evaluation_deadline_ms=signal.evaluation_deadline_ms, snapshot=signal.snapshot,
            dedupe_key=namespace, dedupe_until_ms=dedupe_until)
        if record.signal_id in self.records:
            return False, "duplicate_signal_id"
        self.records[record.signal_id] = asdict(record)
        self.save()
        self.append_event({"event": "SIGNAL_REGISTERED", "signal_id": record.signal_id,
                          "timestamp_ms": int(time.time() * 1000), "status": record.status})
        return True, record.signal_id
