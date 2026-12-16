import unittest
from unittest.mock import patch

from sol_market.providers.gateway import MarketDataGateway, WhaleDataGateway
from sol_market.ingestion import normalize_market_payload


class FakeHttp:
    def __init__(self, *args, **kwargs):
        self.calls = []

    def get(self, url, params=None):
        self.calls.append((url, params))
        candles = []
        start = 1_800_000_000_000
        for i in range(100):
            open_time = start + i * 300_000
            candles.append({
                "open_time": open_time, "close_time": open_time + 299_999,
                "open": 100, "high": 102, "low": 99, "close": 101,
                "volume": 10, "quote_volume": 1000, "trades": 20,
                "taker_buy_base_volume": 6,
            })
        return {
            "ok": True, "symbol": "SOLUSDT", "interval": params["interval"],
            "fetched_at": "2027-01-16T00:00:00+00:00",
            "market": {
                "open_interest_contracts": 12345,
                "mark_price": 100,
                "funding_rate": 0.0001,
                "next_funding_time": 1_800_000_600_000,
            },
            "candles": candles,
        }


class MarketGatewayAdapterTests(unittest.TestCase):
    @patch("sol_market.providers.gateway.JsonHttpClient", FakeHttp)
    def test_adapts_deployed_worker_payload_to_ingestion_contract(self):
        gateway = MarketDataGateway(
            "https://example.workers.dev/v1/sol/market", "token"
        )
        payload = gateway.snapshot()

        self.assertEqual(len(payload["candles"]), 6)
        self.assertEqual(len(payload["open_interest"]), 1)
        self.assertEqual(payload["open_interest"][0]["interval"], "5m")
        self.assertEqual({x["interval"] for x in payload["taker_flow"]},
                         {"5m", "15m", "30m", "1h", "2h", "4h", "8h"})
        self.assertEqual(payload["funding"][0]["funding_rate"], 0.0001)
        self.assertEqual(payload["source_status"]["binance"]["status"], "ok")
        normalized = normalize_market_payload(payload)
        self.assertEqual(len(normalized["market_candles"]), 600)
        self.assertEqual(len(normalized["oi_snapshots"]), 1)
        self.assertEqual(len(normalized["taker_flow_snapshots"]), 7)

    def test_whale_gateway_accepts_root_or_full_endpoint(self):
        root = WhaleDataGateway("https://example.workers.dev", "token")
        full = WhaleDataGateway(
            "https://example.workers.dev/v1/sol/perpetual/whales", "token"
        )
        self.assertTrue(root.endpoint.endswith("/v1/sol/perpetual/whales"))
        self.assertEqual(root.endpoint, full.endpoint)

    @patch("sol_market.providers.gateway.JsonHttpClient", FakeHttp)
    def test_accepts_gateway_root_url(self):
        gateway = MarketDataGateway("https://example.workers.dev", "token")
        self.assertTrue(gateway.endpoint.endswith("/v1/sol/market"))


if __name__ == "__main__":
    unittest.main()
