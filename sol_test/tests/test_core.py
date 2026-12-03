import unittest
from sol_test.indicators import sma,ema,rsi
from sol_test.optimizer import accept
from sol_test.strategy import predict
from sol_test.simulation import open_trade
class Tests(unittest.TestCase):
 def test_indicators(self):
  self.assertEqual(sma([1,2,3],3),2);self.assertAlmostEqual(ema([1,2,3],2),2.5);self.assertEqual(rsi(list(range(20))),100)
 def test_optimizer_fail_closed(self):self.assertFalse(accept({"samples":4})[0])
 def test_directional_trade_can_seed_calibration(self):
  d={"trend":{"score":1},"momentum":{"score":1},"derivatives_position":{"score":0},"aggressive_flow":{"score":1},"sentiment_positioning":{"score":0},"order_book":{"score":0},"volatility_risk":{"atr14":1},"atr_by_horizon":{"2h":1,"4h":2},"meta":{"close":100}}
  state={"trades":{}}
  p=predict(d,"2h",state,1234)
  self.assertEqual(p["direction"],"LONG");self.assertIsNone(p["probability_tp"])
  self.assertIsNotNone(open_trade(p))
if __name__=="__main__":unittest.main()
