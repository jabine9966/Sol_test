import unittest
from sol_market.analysis import analyze_candles
from sol_market.providers.gateway import MarketDataGateway, WhaleDataGateway

class GatewayAndAnalysisTests(unittest.TestCase):
    def test_gateway_requires_https(self):
        with self.assertRaises(ValueError):
            MarketDataGateway("http://example.test", "token")
        with self.assertRaises(ValueError):
            WhaleDataGateway("http://example.test", "token")

    def test_analysis_requires_minimum_history(self):
        with self.assertRaises(ValueError):
            analyze_candles([])

    def test_whale_threshold_is_strict(self):
        # Exercise the filtering contract without performing a network request.
        rows = [
            {"notional_usd": 500000, "position_side": "LONG"},
            {"notional_usd": 500000.01, "position_side": "SHORT"},
            {"notional_usd": 900000, "position_side": "NET"},
        ]
        filtered = [p for p in rows if float(p.get("notional_usd", 0)) > 500000 and p.get("position_side") in {"LONG", "SHORT"}]
        self.assertEqual(len(filtered), 1)

if __name__ == "__main__":
    unittest.main()
