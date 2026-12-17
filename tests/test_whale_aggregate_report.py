import unittest
from sol_market.report import _build_whale_aggregate, _build_whale_report


class WhaleAggregateReportTests(unittest.TestCase):
    def test_directional_totals_and_exchange_matched_oi(self):
        records = [
            {"exchange": "binance", "direction": "LONG", "position_size": 100.0,
             "notional_usd": 600000.0, "captured_at": "2026-12-17T08:00:00+00:00"},
            {"exchange": "binance", "direction": "SHORT", "position_size": 50.0,
             "notional_usd": 300000.0, "captured_at": "2026-12-17T08:01:00+00:00"},
            {"exchange": "hyperliquid", "direction": "LONG", "position_size": 80.0,
             "notional_usd": 480000.0, "captured_at": "2026-12-17T08:00:00+00:00"},
        ]
        oi = [{"exchange": "binance", "interval": "15m", "oi_usd": 10000000.0,
               "captured_at": "2026-12-17T08:00:00+00:00"}]
        lines = "\n".join(_build_whale_aggregate(records, oi))
        self.assertIn("1,080,000", lines)
        self.assertIn("10.00%", lines)
        self.assertIn("缺少该交易所OI", lines)
        self.assertIn("不可比", lines)

    def test_whale_position_period_changes_are_preserved(self):
        accounts = [{"id": 1, "account_key": "wallet-1", "account_label": "wallet-1"}]
        snapshots = [
            {"whale_account_id": 1, "exchange": "binance", "symbol": "SOLUSDT",
             "position_side": "LONG", "position_size": 10, "notional_usd": 600000,
             "captured_at": "2026-12-17T07:45:00+00:00"},
            {"whale_account_id": 1, "exchange": "binance", "symbol": "SOLUSDT",
             "position_side": "LONG", "position_size": 12, "notional_usd": 720000,
             "captured_at": "2026-12-17T08:00:00+00:00"},
        ]
        _, _, rows = _build_whale_report(snapshots, accounts)
        self.assertEqual(rows[0]["period_change_values"]["15m"]["size"], 2.0)
        self.assertEqual(rows[0]["period_change_values"]["15m"]["notional"], 120000.0)


if __name__ == "__main__":
    unittest.main()
