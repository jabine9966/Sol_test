import unittest
from sol_market.ingestion import normalize_market_payload, normalize_whale_payload


class IngestionNormalizationTests(unittest.TestCase):
    def test_market_payload_maps_candles_and_flow(self):
        payload = {
            "as_of": "2026-01-01T00:15:00Z",
            "candles": {"15m": [{
                "open_time": "2026-01-01T00:00:00Z", "close_time": "2026-01-01T00:15:00Z",
                "open": 100, "high": 102, "low": 99, "close": 101, "volume": 50
            }]},
            "open_interest": [{"interval": "15m", "captured_at": "2026-01-01T00:15:00Z", "oi_usd": 5000}],
            "taker_flow": [{"interval": "15m", "captured_at": "2026-01-01T00:15:00Z", "taker_buy_volume": 20}],
            "source_status": {"binance": {"status": "ok"}}
        }
        result = normalize_market_payload(payload)
        self.assertEqual(len(result["market_candles"]), 1)
        self.assertEqual(result["market_candles"][0]["close"], 101.0)
        self.assertEqual(result["oi_snapshots"][0]["oi_usd"], 5000.0)
        self.assertEqual(result["taker_flow_snapshots"][0]["taker_buy_volume"], 20.0)

    def test_bad_source_status_blocks_ingestion(self):
        payload = {
            "as_of": "2026-01-01T00:15:00Z", "candles": {"15m": []},
            "source_status": {"binance": {"status": "stale"}}
        }
        with self.assertRaisesRegex(ValueError, "not healthy"):
            normalize_market_payload(payload)

    def test_naive_timestamps_rejected(self):
        payload = {
            "as_of": "2026-01-01T00:15:00", "candles": {"15m": []},
            "source_status": {"binance": {"status": "ok"}}
        }
        with self.assertRaisesRegex(ValueError, "timezone"):
            normalize_market_payload(payload)

    def test_whale_threshold_strict_and_sides_separate(self):
        payload = {"as_of": "2026-01-01T00:15:00Z", "positions": [
            {"exchange": "binance", "account_key": "a", "position_side": "LONG", "notional_usd": 500000, "captured_at": "2026-01-01T00:15:00Z"},
            {"exchange": "binance", "account_key": "b", "position_side": "SHORT", "notional_usd": 500000.01, "captured_at": "2026-01-01T00:15:00Z", "last_event": "increase", "opened_at": "2026-01-01T00:00:00Z"}
        ]}
        rows = normalize_whale_payload(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["position_side"], "SHORT")
        self.assertEqual(rows[0]["metadata"]["last_event"], "increase")

    def test_market_structure_group_uses_database_enum(self):
        payload = {
            "as_of": "2026-01-01T00:15:00Z",
            "candles": {"15m": [{
                "open_time": "2026-01-01T00:00:00Z", "close_time": "2026-01-01T00:15:00Z",
                "open": 100, "high": 102, "low": 99, "close": 101
            }]},
            "open_interest": [{"interval": "15m", "oi_usd": 100}],
            "taker_flow": [{"interval": "15m", "taker_buy_volume": 10}],
            "market_structure": [{
                "interval": "15m", "structure_type": "account_ratio", "trader_group": "all",
                "captured_at": "2026-01-01T00:15:00Z"
            }],
            "source_status": {"binance": {"status": "ok"}}
        }
        result = normalize_market_payload(payload)
        self.assertEqual(result["market_structure_snapshots"][0]["trader_group"], "all_accounts")

    def test_empty_core_derivatives_blocks_market_ingestion(self):
        payload = {
            "as_of": "2026-01-01T00:15:00Z",
            "candles": {"15m": [{
                "open_time": "2026-01-01T00:00:00Z", "close_time": "2026-01-01T00:15:00Z",
                "open": 100, "high": 102, "low": 99, "close": 101
            }]},
            "open_interest": [], "taker_flow": [],
            "source_status": {"binance": {"status": "ok"}}
        }
        with self.assertRaisesRegex(ValueError, "open-interest"):
            normalize_market_payload(payload)

    def test_whale_payload_requires_as_of_timestamp(self):
        with self.assertRaisesRegex(ValueError, "whale.as_of"):
            normalize_whale_payload({"positions": []})

    def test_invalid_candle_ohlc_rejected(self):
        payload = {
            "as_of": "2026-01-01T00:15:00Z",
            "candles": {"15m": [{
                "open_time": "2026-01-01T00:00:00Z", "close_time": "2026-01-01T00:15:00Z",
                "open": 100, "high": 99, "low": 98, "close": 100
            }]},
            "source_status": {"binance": {"status": "ok"}}
        }
        with self.assertRaisesRegex(ValueError, "OHLC"):
            normalize_market_payload(payload)


if __name__ == "__main__":
    unittest.main()
