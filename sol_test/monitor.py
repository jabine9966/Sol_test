"""5-minute signal monitor for entry and TP/SL signal roles.

Entry signals: one-hour validity; once entered, TP/SL outcomes are monitored for
four hours. Independent TP or SL signals: four-hour validity. Expiry is not a
win/loss. Missing bars and same-bar paired TP/SL ambiguity fail closed.
"""
from __future__ import annotations
from typing import Any, Callable
from .signals import SignalLedger, SignalStatus, ENTRY_VALIDITY_MS, TP_SL_VALIDITY_MS

FIVE_MIN_MS = 5 * 60 * 1000
TERMINAL = {SignalStatus.TP_HIT.value, SignalStatus.SL_HIT.value,
            SignalStatus.ENTRY_EXPIRED.value, SignalStatus.OUTCOME_EXPIRED.value,
            SignalStatus.DATA_UNAVAILABLE.value, SignalStatus.AMBIGUOUS.value}

class SignalMonitor:
    def __init__(self, ledger: SignalLedger) -> None:
        self.ledger = ledger

    def _transition(self, record: dict[str, Any], signal_id: str, new_status: str,
                    event_name: str, **extra: Any) -> None:
        old_status = record.get("status")
        record["status"] = new_status
        record.update(extra)
        self.ledger.save()
        self.ledger.append_event({"event": event_name, "signal_id": signal_id,
                                 "timestamp_ms": extra.get("outcome_timestamp_ms") or extra.get("entry_timestamp_ms"),
                                 "from": old_status, "to": new_status, **extra})

    @staticmethod
    def _entry_hit(record: dict[str, Any], candle: dict[str, Any],
                   evaluator: Callable[..., Any] | None = None,
                   history: list[dict[str, Any]] | None = None,
                   monitor_context: dict[str, Any] | None = None) -> tuple[bool, float | None] | None:
        rule = record.get("entry_rule") or {}
        rule_type = rule.get("type", "price_touch")
        trigger = rule.get("trigger_price", record.get("signal_price"))
        if trigger is None:
            return False, None
        trigger = float(trigger)
        direction = record.get("direction")
        if rule_type == "price_touch":
            hit = float(candle["low"]) <= trigger if direction == "LONG" else float(candle["high"]) >= trigger
            return hit, trigger
        if rule_type == "close_above":
            return float(candle["close"]) >= trigger, float(candle["close"])
        if rule_type == "close_below":
            return float(candle["close"]) <= trigger, float(candle["close"])
        if rule_type == "custom":
            if evaluator is None:
                return None
            result = evaluator(record, candle, history or [], monitor_context or {})
            if result is None:
                return None
            if isinstance(result, tuple):
                fill_price = result[1] if result[1] is not None else rule.get("trigger_price", candle["close"])
                return bool(result[0]), float(fill_price)
            return bool(result), float(rule.get("trigger_price", candle["close"]))
        return None

    @staticmethod
    def _exit_hits(record: dict[str, Any], candle: dict[str, Any]) -> tuple[bool, bool]:
        direction = record["direction"]
        tp, sl = float(record["take_profit"]), float(record["stop_loss"])
        if direction == "LONG":
            return float(candle["high"]) >= tp, float(candle["low"]) <= sl
        return float(candle["low"]) <= tp, float(candle["high"]) >= sl

    @staticmethod
    def _standalone_role_hit(record: dict[str, Any], candle: dict[str, Any]) -> bool:
        role, direction = record["signal_role"], record["direction"]
        rule = record.get("entry_rule") or {}
        target = rule.get("trigger_price")
        if target is None:
            target = record.get("take_profit") if role == "TP" else record.get("stop_loss")
        if target is None:
            return False
        target = float(target)
        if role == "TP":
            return float(candle["high"]) >= target if direction == "LONG" else float(candle["low"]) <= target
        return float(candle["low"]) <= target if direction == "LONG" else float(candle["high"]) >= target

    def process(self, five_minute_candles: list[dict[str, Any]],
                 entry_evaluators: dict[str, Callable[..., Any]] | None = None,
                 monitor_context: dict[str, Any] | None = None) -> dict[str, int]:
        candles = sorted((c for c in five_minute_candles if c.get("confirmed")),
                         key=lambda c: int(c["ts"]))
        counts = {"entry_triggered": 0, "tp": 0, "sl": 0, "entry_expired": 0,
                  "outcome_expired": 0, "ambiguous": 0, "data_unavailable": 0}
        if not candles:
            return counts
        first_ts, latest_ts = int(candles[0]["ts"]), int(candles[-1]["ts"])
        for signal_id, record in list(self.ledger.records.items()):
            status = record.get("status")
            if status in TERMINAL:
                continue
            signal_ts = int(record["signal_timestamp_ms"])
            last_ts = record.get("last_monitor_ts")
            # If the signal's monitoring window predates available 5m history,
            # it cannot be retrospectively classified as expired or successful.
            if last_ts is None and signal_ts < first_ts - FIVE_MIN_MS:
                self._transition(record, signal_id, SignalStatus.DATA_UNAVAILABLE.value,
                                "MONITOR_HISTORY_MISSING", outcome="DATA_UNAVAILABLE",
                                outcome_timestamp_ms=first_ts)
                counts["data_unavailable"] += 1
                continue
            relevant = [c for c in candles if int(c["ts"]) >= signal_ts
                        and (last_ts is None or int(c["ts"]) > int(last_ts))]
            if not relevant:
                continue
            if last_ts is None and int(relevant[0]["ts"]) > signal_ts + FIVE_MIN_MS:
                self._transition(record, signal_id, SignalStatus.DATA_UNAVAILABLE.value,
                                "MONITOR_START_GAP", outcome="DATA_UNAVAILABLE",
                                outcome_timestamp_ms=int(relevant[0]["ts"]))
                counts["data_unavailable"] += 1
                continue
            role = record.get("signal_role", "ENTRY")
            for candle in relevant:
                ts, candle_end = int(candle["ts"]), int(candle["ts"]) + FIVE_MIN_MS
                if last_ts is not None and ts - int(last_ts) > FIVE_MIN_MS:
                    self._transition(record, signal_id, SignalStatus.DATA_UNAVAILABLE.value,
                                    "DATA_GAP", outcome="DATA_UNAVAILABLE", outcome_timestamp_ms=ts)
                    counts["data_unavailable"] += 1
                    break
                # Independently generated TP and SL signals use a 4-hour window.
                if role in {"TP", "SL"} and status == SignalStatus.WAITING_ENTRY.value:
                    deadline = int(record["entry_deadline_ms"])
                    if ts >= deadline:
                        self._transition(record, signal_id, SignalStatus.OUTCOME_EXPIRED.value,
                                        "ROLE_SIGNAL_EXPIRED", outcome="OUTCOME_EXPIRED",
                                        outcome_timestamp_ms=deadline)
                        counts["outcome_expired"] += 1
                        break
                    hit = self._standalone_role_hit(record, candle)
                    record["last_monitor_ts"] = ts
                    if hit:
                        new_status = SignalStatus.TP_HIT.value if role == "TP" else SignalStatus.SL_HIT.value
                        outcome = role
                        event = "TP_SIGNAL_TRIGGERED" if role == "TP" else "SL_SIGNAL_TRIGGERED"
                        self._transition(record, signal_id, new_status, event, outcome=outcome,
                                        outcome_timestamp_ms=candle_end,
                                        outcome_price=float(record.get("entry_rule", {}).get("trigger_price") or
                                            record.get("take_profit" if role == "TP" else "stop_loss")))
                        counts["tp" if role == "TP" else "sl"] += 1
                        break
                    self.ledger.save()
                    last_ts = ts
                    continue
                if status == SignalStatus.WAITING_ENTRY.value:
                    deadline = int(record["entry_deadline_ms"])
                    if ts >= deadline:
                        self._transition(record, signal_id, SignalStatus.ENTRY_EXPIRED.value,
                                        "ENTRY_EXPIRED", outcome="ENTRY_EXPIRED", outcome_timestamp_ms=deadline)
                        counts["entry_expired"] += 1
                        break
                    error_note = None
                    try:
                        evaluated = self._entry_hit(record, candle,
                            (entry_evaluators or {}).get(record.get("strategy_id")),
                            [x for x in candles if int(x["ts"]) <= ts], monitor_context)
                    except Exception as exc:
                        evaluated = None
                        error_note = f"{type(exc).__name__}: {exc}"
                    if evaluated is None:
                        self._transition(record, signal_id, SignalStatus.DATA_UNAVAILABLE.value,
                                        "ENTRY_RULE_NOT_EVALUABLE", outcome="DATA_UNAVAILABLE",
                                        outcome_timestamp_ms=ts, monitor_error=error_note)
                        counts["data_unavailable"] += 1
                        break
                    hit, entry_px = evaluated
                    record["last_monitor_ts"] = ts
                    if hit:
                        if candle_end > deadline:
                            self._transition(record, signal_id, SignalStatus.AMBIGUOUS.value,
                                            "ENTRY_DEADLINE_AMBIGUOUS", outcome="AMBIGUOUS",
                                            outcome_timestamp_ms=deadline)
                            counts["ambiguous"] += 1
                            break
                        entry_ts = candle_end
                        record["entry_timestamp_ms"] = entry_ts
                        record["entry_price"] = entry_px
                        record["evaluation_deadline_ms"] = entry_ts + TP_SL_VALIDITY_MS
                        record["status"] = SignalStatus.IN_POSITION.value
                        record["last_monitor_ts"] = ts
                        self.ledger.save()
                        self.ledger.append_event({"event": "ENTRY_TRIGGERED", "signal_id": signal_id,
                                                "timestamp_ms": entry_ts, "entry_price": entry_px})
                        counts["entry_triggered"] += 1
                        # OHLC cannot establish whether exits happened after entry
                        # in this same 5m candle. Any exit touch is marked ambiguous.
                        tp_hit, sl_hit = self._exit_hits(record, candle)
                        if tp_hit or sl_hit:
                            self._transition(record, signal_id, SignalStatus.AMBIGUOUS.value,
                                            "ENTRY_CANDLE_EXIT_AMBIGUOUS", outcome="AMBIGUOUS",
                                            outcome_timestamp_ms=candle_end)
                            counts["ambiguous"] += 1
                            break
                        status = SignalStatus.IN_POSITION.value
                    else:
                        self.ledger.save()
                        status = SignalStatus.WAITING_ENTRY.value
                    last_ts = ts
                    continue
                if status == SignalStatus.IN_POSITION:
                    deadline = int(record["evaluation_deadline_ms"])
                    record["last_monitor_ts"] = ts
                    if ts >= deadline:
                        self._transition(record, signal_id, SignalStatus.OUTCOME_EXPIRED.value,
                                        "TP_SL_WINDOW_EXPIRED", outcome="OUTCOME_EXPIRED",
                                        outcome_timestamp_ms=deadline)
                        counts["outcome_expired"] += 1
                        break
                    if candle_end > deadline:
                        tp_hit, sl_hit = self._exit_hits(record, candle)
                        if tp_hit or sl_hit:
                            self._transition(record, signal_id, SignalStatus.AMBIGUOUS.value,
                                            "TP_SL_DEADLINE_AMBIGUOUS", outcome="AMBIGUOUS",
                                            outcome_timestamp_ms=deadline)
                            counts["ambiguous"] += 1
                        else:
                            self._transition(record, signal_id, SignalStatus.OUTCOME_EXPIRED.value,
                                            "TP_SL_WINDOW_EXPIRED", outcome="OUTCOME_EXPIRED",
                                            outcome_timestamp_ms=deadline)
                            counts["outcome_expired"] += 1
                        break
                    tp_hit, sl_hit = self._exit_hits(record, candle)
                    if tp_hit and sl_hit:
                        self._transition(record, signal_id, SignalStatus.AMBIGUOUS.value,
                                        "TP_SL_BOTH_TOUCHED", outcome="AMBIGUOUS",
                                        outcome_timestamp_ms=candle_end)
                        counts["ambiguous"] += 1
                        break
                    if tp_hit:
                        self._transition(record, signal_id, SignalStatus.TP_HIT.value,
                                        "TAKE_PROFIT_HIT", outcome="TP",
                                        outcome_timestamp_ms=candle_end, outcome_price=float(record["take_profit"]))
                        counts["tp"] += 1
                        break
                    if sl_hit:
                        self._transition(record, signal_id, SignalStatus.SL_HIT.value,
                                        "STOP_LOSS_HIT", outcome="SL",
                                        outcome_timestamp_ms=candle_end, outcome_price=float(record["stop_loss"]))
                        counts["sl"] += 1
                        break
                    self.ledger.save()
                    last_ts = ts
                    continue
                self._transition(record, signal_id, SignalStatus.DATA_UNAVAILABLE.value,
                                "UNKNOWN_SIGNAL_STATE", outcome="DATA_UNAVAILABLE",
                                outcome_timestamp_ms=ts)
                counts["data_unavailable"] += 1
                break
        return counts
