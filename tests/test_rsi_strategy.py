import unittest
from datetime import datetime, timezone
from sol_market.strategies.rsi_trend import detect_rsi_signals

class RsiStrategyTests(unittest.TestCase):
    def test_requires_minimum_history(self):
        self.assertEqual(detect_rsi_signals([], "15m"), [])

    def test_timestamps_must_be_timezone_aware(self):
        candles = [{"open_time":"2026-01-01T00:00:00", "close_time":"2026-01-01T00:15:00", "high":2, "low":1, "close":1.5} for _ in range(16)]
        with self.assertRaises(ValueError):
            detect_rsi_signals(candles, "15m")

if __name__ == "__main__":
    unittest.main()
