import unittest
from sol_test.ma30_ema10_cross import MA30EMA10CrossPlugin


def snapshot(tf, ma, ema, confirmed=True, candle_ts=900000):
    candle = {"ts": candle_ts, "open": 100, "high": 110, "low": 90,
              "close": 105, "confirmed": confirmed}
    return {"indicator_series": {tf: {"series": {"ma30": ma, "ema10": ema},
                                      "candles": [candle] * len(ma)}}}


class MA30EMA10CrossTests(unittest.TestCase):
    def test_golden_cross_emits_long_with_midpoint_and_risk(self):
        signal = MA30EMA10CrossPlugin("15m").evaluate(snapshot("15m", [100, 101], [99, 102]))[0]
        self.assertEqual(signal.direction, "LONG")
        self.assertEqual(signal.signal_type, "MA30-EMA10-GOLDEN")
        self.assertEqual(signal.signal_price, 100)
        self.assertAlmostEqual(signal.take_profit, 101.2)
        self.assertAlmostEqual(signal.stop_loss, 97.5)
        self.assertEqual(signal.signal_timestamp_ms, 1800000)
        self.assertEqual(signal.entry_deadline_ms, signal.signal_timestamp_ms + 3600000)
        self.assertEqual(signal.evaluation_deadline_ms, signal.signal_timestamp_ms + 14400000)

    def test_death_cross_emits_short(self):
        signal = MA30EMA10CrossPlugin("30m").evaluate(
            snapshot("30m", [100, 99], [101, 98], candle_ts=1800000))[0]
        self.assertEqual(signal.direction, "SHORT")
        self.assertEqual(signal.signal_type, "MA30-EMA10-DEATH")
        self.assertAlmostEqual(signal.take_profit, 98.8)
        self.assertAlmostEqual(signal.stop_loss, 102.5)
        self.assertEqual(signal.signal_timestamp_ms, 3600000)

    def test_no_signal_without_cross_or_confirmed_candle(self):
        self.assertEqual(MA30EMA10CrossPlugin("15m").evaluate(
            snapshot("15m", [100, 101], [99, 100])), [])
        self.assertEqual(MA30EMA10CrossPlugin("15m").evaluate(
            snapshot("15m", [100, 101], [99, 102], confirmed=False)), [])

    def test_missing_indicator_values_do_not_signal(self):
        self.assertEqual(MA30EMA10CrossPlugin("15m").evaluate(
            snapshot("15m", [None, 101], [99, 102])), [])


if __name__ == "__main__":
    unittest.main()
