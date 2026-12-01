import unittest
from sol_test.indicator_engine import build_indicator_snapshot

def make_candles(n=150):
    out=[]
    for i in range(n):
        close=100+i*0.15
        out.append({"ts":i*300000,"open":close-0.05,"high":close+0.4,"low":close-0.4,
                    "close":close,"volume":1.0,"confirmed":True})
    return out

class IndicatorEngineTests(unittest.TestCase):
    def test_shared_series_have_matching_length(self):
        result=build_indicator_snapshot(make_candles())
        series=result["series"]
        self.assertEqual(len(result["timestamps"]),150)
        self.assertEqual(len(series["ma20"]),150)
        self.assertEqual(len(series["ema55"]),150)
        self.assertEqual(len(series["rsi14"]),150)
        self.assertEqual(len(series["adx14"]),150)
        self.assertIsNotNone(series["ma120"][-1])
        self.assertIsNotNone(series["supertrend"][-1])

if __name__ == "__main__":
    unittest.main()
