import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from sol_market.providers.gateway import MarketDataGateway, WhaleDataGateway
from sol_market.ingestion import normalize_market_payload


AS_OF = "2027-01-16T00:00:00+00:00"


class FakeHttp:
    def __init__(self, *args, **kwargs):
        self.calls = []

    def get(self, url, params=None):
        self.calls.append((url, params))
        candles = {}
        start = 1_800_000_000_000
        for timeframe in ("5m", "15m", "30m", "1h", "2h", "4h"):
            rows = []
            for i in range(100):
                open_ms = start + i * 300_000
                rows.append({
                    "open_time": datetime.fromtimestamp(open_ms / 1000, tz=timezone.utc).isoformat(),
                    "close_time": datetime.fromtimestamp((open_ms + 299_999) / 1000, tz=timezone.utc).isoformat(),
                    "open": 100, "high": 102, "low": 99, "close": 101,
                    "volume": 10, "quote_volume": 1000, "trades": 20,
                    "taker_buy_base_volume": 6,
                })
            candles[timeframe] = rows
        windows = ("5m", "15m", "30m", "1h", "2h", "4h", "8h")
        return {
            "ok": True, "symbol": "SOLUSDT", "as_of": AS_OF, "candles": candles,
            "open_interest": [{
                "source": "binance", "exchange": "binance", "symbol": "SOLUSDT",
                "interval": w, "captured_at": AS_OF, "oi_contracts": 12345,
                "oi_usd": 1234500, "oi_change": 1000, "oi_change_pct": 0.1,
            } for w in windows],
            "taker_flow": [{
                "source": "binance", "exchange": "binance", "symbol": "SOLUSDT",
                "interval": w, "captured_at": AS_OF, "taker_buy_volume": 6,
                "taker_sell_volume": 4, "volume_delta": 2, "cvd_value": 2,
            } for w in windows],
            "market_structure": [], "funding": [{
                "source": "binance", "exchange": "binance", "symbol": "SOLUSDT",
                "funding_rate": 0.0001, "captured_at": AS_OF,
                "next_funding_time": "2027-01-16T08:00:00+00:00",
            }],
            "liquidations": [],
            "source_status": {"binance": {"status": "ok"}},
        }


class MarketGatewayAdapterTests(unittest.TestCase):
    @patch("sol_market.providers.gateway.JsonHttpClient", FakeHttp)
    def test_adapts_aggregated_worker_payload_to_ingestion_contract(self):
        gateway = MarketDataGateway(
            "https://example.workers.dev/v1/sol/market", "token"
        )
        payload = gateway.snapshot()
        self.assertTrue(gateway.endpoint.endswith("/v1/sol/perpetual/snapshot"))
        self.assertEqual(len(payload["candles"]), 6)
        normalized = normalize_market_payload(payload)
        self.assertEqual(len(normalized["market_candles"]), 600)
        self.assertEqual(len(normalized["oi_snapshots"]), 7)
        self.assertEqual(len(normalized["taker_flow_snapshots"]), 7)
        self.assertEqual(len(normalized["funding_rate_snapshots"]), 1)

    @patch("sol_market.providers.gateway.JsonHttpClient", FakeHttp)
    def test_accepts_gateway_root_url(self):
        gateway = MarketDataGateway("https://example.workers.dev", "token")
        self.assertTrue(gateway.endpoint.endswith("/v1/sol/perpetual/snapshot"))

    def test_whale_gateway_accepts_root_or_full_endpoint(self):
        root = WhaleDataGateway("https://example.workers.dev", "token")
        full = WhaleDataGateway(
            "https://example.workers.dev/v1/sol/perpetual/whales", "token"
        )
        self.assertTrue(root.endpoint.endswith("/v1/sol/perpetual/whales"))
        self.assertEqual(root.endpoint, full.endpoint)


if __name__ == "__main__":
    unittest.main()
