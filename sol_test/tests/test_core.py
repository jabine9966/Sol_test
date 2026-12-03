import unittest
from sol_test.indicators import sma,ema,rsi
from sol_test.optimizer import accept
from sol_test.strategy import predict
from sol_test.simulation import open_trade
from sol_test.models import Candle
from sol_test.quality import _check_candles,DataQualityError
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
    def test_quality_accepts_contiguous_confirmed_candles(self):
        step=5*60*1000
        start=1796000000000
        start=(start//step)*step
        candles=[Candle(start+i*step,100,102,99,101,10,10,True) for i in range(70)]
        result=_check_candles("5m",candles,start+69*step+60_000)
        self.assertEqual(result["confirmed"],70)
        self.assertEqual(result["gap_count"],0)
    def test_quality_rejects_duplicate_candles(self):
        step=5*60*1000
        start=(1796000000000//step)*step
        candles=[Candle(start+i*step,100,102,99,101,10,10,True) for i in range(70)]
        candles[40]=candles[39]
        with self.assertRaises(DataQualityError):
            _check_candles("5m",candles,start+69*step+60_000)
    def test_quality_rejects_candle_gaps(self):
        step=5*60*1000
        start=(1796000000000//step)*step
        candles=[Candle(start+i*step,100,102,99,101,10,10,True) for i in range(70)]
        candles[40]=Candle(candles[40].ts+step,*[candles[40].open,candles[40].high,candles[40].low,candles[40].close,candles[40].volume,candles[40].volume_ccy],True)
        with self.assertRaises(DataQualityError):
            _check_candles("5m",candles,start+69*step+60_000)
    def test_quality_rejects_invalid_ohlc(self):
        step=5*60*1000
        start=(1796000000000//step)*step
        candles=[Candle(start+i*step,100,102,99,101,10,10,True) for i in range(70)]
        candles[20]=Candle(candles[20].ts,100,98,99,101,10,10,True)
        with self.assertRaises(DataQualityError):
            _check_candles("5m",candles,start+69*step+60_000)
if __name__=="__main__":unittest.main()
