import unittest
from sol_test.rsi_trend import RSITrendPlugin

def snapshot(tf, previous, current, candle_ts=900000):
    candle = {"ts": candle_ts, "open": 100, "high": 110, "low": 90, "close": 105, "confirmed": True}
    return {"indicator_series": {tf: {"series": {"rsi14": [previous, current]}, "candles": [candle, candle]}}}

class RSITrendTests(unittest.TestCase):
    def test_upward_cross_50_only(self):
        signals = RSITrendPlugin("15m").evaluate(snapshot("15m", 48, 55))
        self.assertEqual([s.signal_type for s in signals], ["RSI-L50"])
        s = signals[0]
        self.assertEqual(s.signal_price, 100)
        self.assertAlmostEqual(s.take_profit, 101.2)
        self.assertAlmostEqual(s.stop_loss, 97.5)
        self.assertEqual(s.signal_timestamp_ms, 1800000)

    def test_cross_70_can_emit_both_long_signals(self):
        signals = RSITrendPlugin("30m").evaluate(snapshot("30m", 49, 72, candle_ts=1800000))
        self.assertEqual({s.signal_type for s in signals}, {"RSI-L50", "RSI-L70"})
        self.assertEqual(len(signals), 2)

    def test_downward_cross_30_can_emit_both_short_signals(self):
        signals = RSITrendPlugin("15m").evaluate(snapshot("15m", 32, 28))
        self.assertEqual({s.signal_type for s in signals}, {"RSI-S50", "RSI-S30"})
        for s in signals:
            self.assertEqual(s.direction, "SHORT")
            self.assertAlmostEqual(s.take_profit, 98.8)
            self.assertAlmostEqual(s.stop_loss, 102.5)

    def test_no_signal_without_cross_or_confirmed_bar(self):
        self.assertEqual(RSITrendPlugin("15m").evaluate(snapshot("15m", 54, 60)), [])
        snap = snapshot("15m", 49, 52)
        snap["indicator_series"]["15m"]["candles"][-1]["confirmed"] = False
        self.assertEqual(RSITrendPlugin("15m").evaluate(snap), [])

    def test_cross_level_boundary_semantics(self):
        self.assertEqual([s.signal_type for s in RSITrendPlugin("15m").evaluate(snapshot("15m", 50, 50.01))], ["RSI-L50"])
        self.assertEqual([s.signal_type for s in RSITrendPlugin("15m").evaluate(snapshot("15m", 70, 70.01))], ["RSI-L50", "RSI-L70"])
        self.assertEqual([s.signal_type for s in RSITrendPlugin("15m").evaluate(snapshot("15m", 30, 29.99))], ["RSI-S50", "RSI-S30"])

if __name__ == "__main__":
    unittest.main()
