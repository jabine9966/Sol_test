import unittest
from sol_market.indicators import sma, ema, rsi, macd, atr, bollinger

class IndicatorTests(unittest.TestCase):
    def test_sma(self):
        self.assertEqual(sma([1, 2, 3, 4], 3), [None, None, 2.0, 3.0])
    def test_ema_seed_and_length(self):
        result = ema([1, 2, 3, 4], 3)
        self.assertEqual(len(result), 4)
        self.assertAlmostEqual(result[2], 2.0)
    def test_rsi_rising_series(self):
        result = rsi(list(range(1, 20)), 14)
        self.assertAlmostEqual(result[-1], 100.0)
    def test_macd_shape(self):
        result = macd(list(range(1, 60)))
        self.assertEqual(len(result["histogram"]), 59)
    def test_atr_shape(self):
        result = atr([2, 3, 4], [1, 2, 3], [1.5, 2.5, 3.5], 2)
        self.assertEqual(len(result), 3)
    def test_bollinger(self):
        result = bollinger(list(range(1, 22)), 20)
        self.assertIsNone(result["middle"][18])
        self.assertIsNotNone(result["upper"][19])

if __name__ == "__main__":
    unittest.main()
