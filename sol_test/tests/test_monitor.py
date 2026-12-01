import unittest
from sol_test.monitor import SignalMonitor
from sol_test.signals import SignalStatus

class FakeLedger:
    def __init__(self):
        self.records = {}
        self.events = []
    def save(self):
        pass
    def append_event(self, e):
        self.events.append(e)

class MonitorTests(unittest.TestCase):
    def test_entry_touch_then_tp(self):
        ledger = FakeLedger()
        ledger.records["s1"] = {
            "status": SignalStatus.WAITING_ENTRY.value, "signal_role":"ENTRY",
            "signal_timestamp_ms":0, "entry_deadline_ms":3600000,
            "entry_rule":{"type":"price_touch","trigger_price":100},
            "direction":"LONG", "signal_price":100, "take_profit":110, "stop_loss":95,
            "evaluation_deadline_ms":None, "last_monitor_ts":None
        }
        monitor = SignalMonitor(ledger)
        first = [{"ts":0,"open":101,"high":102,"low":99,"close":101,"confirmed":True}]
        result = monitor.process(first)
        self.assertEqual(result["entry_triggered"],1)
        self.assertEqual(ledger.records["s1"]["status"],SignalStatus.IN_POSITION.value)
        second = [{"ts":300000,"open":101,"high":111,"low":100,"close":110,"confirmed":True}]
        result = monitor.process(second)
        self.assertEqual(result["tp"],1)
        self.assertEqual(ledger.records["s1"]["status"],SignalStatus.TP_HIT.value)

    def test_same_bar_tp_sl_ambiguous(self):
        ledger = FakeLedger()
        ledger.records["s2"] = {
            "status": SignalStatus.IN_POSITION.value, "signal_role":"ENTRY",
            "signal_timestamp_ms":0, "entry_timestamp_ms":0,
            "evaluation_deadline_ms":14400000, "entry_rule":{},
            "direction":"LONG", "signal_price":100, "take_profit":110,
            "stop_loss":95, "last_monitor_ts":0
        }
        monitor = SignalMonitor(ledger)
        result = monitor.process([{"ts":300000,"high":112,"low":94,"open":100,"close":105,"confirmed":True}])
        self.assertEqual(result["ambiguous"],1)

    def test_custom_entry_monitor(self):
        ledger = FakeLedger()
        ledger.records["custom"] = {
            "strategy_id":"strategy_custom",
            "status":SignalStatus.WAITING_ENTRY.value, "signal_role":"ENTRY",
            "signal_timestamp_ms":0, "entry_deadline_ms":3600000,
            "entry_rule":{"type":"custom","trigger_price":100},
            "direction":"LONG", "signal_price":100, "take_profit":110, "stop_loss":95,
            "evaluation_deadline_ms":None, "last_monitor_ts":None
        }
        evaluator = lambda record, candle, history, context: (True, 100.0)
        result = SignalMonitor(ledger).process(
            [{"ts":0,"open":101,"high":102,"low":99,"close":101,"confirmed":True}],
            entry_evaluators={"strategy_custom":evaluator})
        self.assertEqual(result["entry_triggered"],1)
        self.assertEqual(result["data_unavailable"],0)
        self.assertEqual(ledger.records["custom"]["status"],SignalStatus.IN_POSITION.value)

    def test_standalone_tp_signal_hit(self):
        ledger = FakeLedger()
        ledger.records["tp"] = {
            "status":SignalStatus.WAITING_ENTRY.value, "signal_role":"TP",
            "signal_timestamp_ms":0, "entry_deadline_ms":14400000,
            "entry_rule":{"trigger_price":110}, "direction":"LONG",
            "signal_price":100, "take_profit":110, "stop_loss":95,
            "evaluation_deadline_ms":14400000, "last_monitor_ts":None
        }
        result = SignalMonitor(ledger).process([{"ts":0,"high":111,"low":100,"open":101,"close":110,"confirmed":True}])
        self.assertEqual(result["tp"],1)
        self.assertEqual(ledger.records["tp"]["status"],SignalStatus.TP_HIT.value)

if __name__ == "__main__":
    unittest.main()
