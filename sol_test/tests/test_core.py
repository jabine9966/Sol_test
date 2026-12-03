import unittest
from sol_test.indicators import sma,ema,rsi
from sol_test.optimizer import accept
class Tests(unittest.TestCase):
 def test_indicators(self):self.assertEqual(sma([1,2,3],3),2);self.assertAlmostEqual(ema([1,2,3],2),2.5);self.assertEqual(rsi(list(range(20))),100)
 def test_optimizer_fail_closed(self):self.assertFalse(accept({"samples":4})[0])
if __name__=="__main__":unittest.main()
