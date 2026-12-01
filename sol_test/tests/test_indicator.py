import unittest
from sol_test.indicators import sma, rsi, bollinger, ema_series

class IndicatorTests(unittest.TestCase):
    def test_sma(self):
        self.assertEqual(sma([1, 2, 3, 4], 3), 3.0)
        self.assertIsNone(sma([1, 2], 3))

    def test_rsi_bounds(self):
        self.assertEqual(rsi([1, 2, 3, 4, 5], 3), 100.0)
        self.assertEqual(rsi([5, 4, 3, 2, 1], 3), 0.0)

    def test_bollinger(self):
        upper, mid, lower = bollinger([1, 2, 3, 4, 5], 5)
        self.assertGreater(upper, mid)
        self.assertLess(lower, mid)

    def test_ema_length(self):
        self.assertEqual(len(ema_series([1, 2, 3], 2)), 3)

if __name__ == "__main__":
    unittest.main()
