import unittest
from sol_test.statistics import calculate_statistics
from sol_test.signals import SignalStatus

class StatisticsTests(unittest.TestCase):
    def test_expired_not_in_win_loss_denominator(self):
        records = {
            "a":{"strategy_id":"s","strategy_version":"1","timeframe":"15m","signal_role":"ENTRY","direction":"LONG","status":SignalStatus.TP_HIT.value},
            "b":{"strategy_id":"s","strategy_version":"1","timeframe":"15m","signal_role":"ENTRY","direction":"LONG","status":SignalStatus.SL_HIT.value},
            "c":{"strategy_id":"s","strategy_version":"1","timeframe":"15m","signal_role":"ENTRY","direction":"LONG","status":SignalStatus.ENTRY_EXPIRED.value},
            "d":{"strategy_id":"s","strategy_version":"1","timeframe":"15m","signal_role":"ENTRY","direction":"LONG","status":SignalStatus.AMBIGUOUS.value},
            "e":{"strategy_id":"s","strategy_version":"1","timeframe":"15m","signal_role":"ENTRY","direction":"LONG","status":SignalStatus.DATA_UNAVAILABLE.value},
        }
        row = calculate_statistics(records)[0]
        self.assertAlmostEqual(row["tp_probability"], 1/3)
        self.assertAlmostEqual(row["sl_probability"], 1/3)
        self.assertAlmostEqual(row["expired_probability"], 1/3)
        self.assertEqual(row["win_rate"], 0.5)
        self.assertEqual(row["ambiguous"], 1)
        self.assertEqual(row["data_unavailable"], 1)

if __name__ == "__main__":
    unittest.main()
