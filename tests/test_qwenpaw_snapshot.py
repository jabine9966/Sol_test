import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from sol_market.providers.qwenpaw import build_market_payload, load_bundle


class QwenPawSnapshotTests(unittest.TestCase):
    def _write(self, root, name, value):
        (root / name).write_text(json.dumps(value), encoding="utf-8")

    def test_closed_candles_and_derivatives_windows_are_normalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            as_of_ms = 1_800_000_000_000
            collected = datetime.fromtimestamp(as_of_ms / 1000, tz=timezone.utc).isoformat()
            files = {
                "klines.json": {"data": {}},
                "open_interest.json": {"data": {"current": {"openInterest": "100"}, "history_5m": []}},
                "taker_flow.json": {"data": []},
                "top_trader_accounts.json": {"data": []},
                "top_trader_positions.json": {"data": []},
                "global_account_ratio.json": {"data": []},
                "orderbook.json": {"data": {"bids": [["99", "10"]], "asks": [["100", "10"]]}},
                "mark_premium_funding.json": {"data": {"premium_index": {
                    "lastFundingRate": "0.0001", "time": as_of_ms, "nextFundingTime": as_of_ms + 8 * 3600000
                }, "funding_history": []}},
            }
            for tf in ("5m", "15m", "30m", "1h", "2h", "4h"):
                step = {"5m": 300000, "15m": 900000, "30m": 1800000, "1h": 3600000, "2h": 7200000, "4h": 14400000}[tf]
                rows = []
                for i in range(40):
                    start = as_of_ms - (40 - i) * step
                    rows.append({
                        "open_time_ms": start, "close_time_ms": start + step - 1,
                        "open": 100, "high": 102, "low": 99, "close": 101,
                        "volume": 5, "quote_volume": 505, "trade_count": 10
                    })
                rows.append({
                    "open_time_ms": as_of_ms, "close_time_ms": as_of_ms + step - 1,
                    "open": 101, "high": 103, "low": 100, "close": 102,
                    "volume": 5, "quote_volume": 510, "trade_count": 10
                })
                files["klines.json"]["data"][tf] = rows

            for i in range(101):
                ts = as_of_ms - (100 - i) * 300000
                files["open_interest.json"]["data"]["history_5m"].append({
                    "sumOpenInterest": str(1000 + i), "sumOpenInterestValue": str((1000 + i) * 100),
                    "timestamp": ts
                })
                files["taker_flow.json"]["data"].append({
                    "buyVol": "12", "sellVol": "8", "buySellRatio": "1.5", "timestamp": ts
                })
                for key in ("top_trader_accounts.json", "top_trader_positions.json"):
                    files[key]["data"].append({
                        "symbol": "SOLUSDT", "longAccount": "0.6", "shortAccount": "0.4",
                        "longShortRatio": "1.5", "timestamp": ts
                    })
            for i in range(40):
                ts = as_of_ms - (39 - i) * 900000
                long_account = 0.70 + i * 0.001
                short_account = 1.0 - long_account
                files["global_account_ratio.json"]["data"].append({
                    "symbol": "SOLUSDT", "longAccount": str(long_account), "shortAccount": str(short_account),
                    "longShortRatio": str(long_account / short_account), "timestamp": ts, "period": "15m"
                })
            # Later timestamps from other native periods must never contaminate the 15m-derived windows.
            files["global_account_ratio.json"]["data"].extend([
                {"symbol": "SOLUSDT", "longAccount": "0.99", "shortAccount": "0.01",
                 "longShortRatio": "99", "timestamp": as_of_ms + 900000, "period": "30m"},
                {"symbol": "SOLUSDT", "longAccount": "0.98", "shortAccount": "0.02",
                 "longShortRatio": "49", "timestamp": as_of_ms + 1800000, "period": "1h"},
            ])

            for name, wrapper in files.items():
                wrapper.update({"schema_version": 1, "symbol": "SOLUSDT", "collected_at": collected, "source": "Binance USD-M Futures"})
                self._write(root, name, wrapper)
            datasets = {name: {"status": "ok"} for name in (
                "klines", "open_interest", "taker_flow", "top_trader_accounts",
                "top_trader_positions", "global_account_ratio", "orderbook", "mark_premium_funding"
            )}
            self._write(root, "manifest.json", {
                "schema_version": 1, "status": "completed", "symbol": "SOLUSDT",
                "collected_at": collected, "datasets": datasets
            })

            bundle = load_bundle(root)
            payload = build_market_payload(bundle)
            self.assertEqual(len(payload["candles"]["15m"]), 40)
            self.assertEqual(payload["open_interest"][-1]["interval"], "8h")
            self.assertEqual(len(payload["market_structure"]), 20)
            all_accounts = next(x for x in payload["market_structure"] if x["trader_group"] == "all_accounts" and x["interval"] == "8h")
            self.assertAlmostEqual(all_accounts["long_ratio"], 0.739)
            self.assertAlmostEqual(all_accounts["metadata"]["baseline_long_ratio"], 0.707)
            self.assertAlmostEqual(all_accounts["metadata"]["long_ratio_change"], 0.032)
            self.assertEqual(
                {x["interval"] for x in payload["market_structure"] if x["trader_group"] == "all_accounts"},
                {"15m", "30m", "1h", "2h", "4h", "8h"},
            )
            self.assertAlmostEqual(payload["open_interest"][0]["metadata"]["baseline_oi_usd"], 109900)
            self.assertAlmostEqual(payload["open_interest"][0]["oi_change_usd"], 100)
            self.assertAlmostEqual(payload["open_interest"][0]["oi_usd"], 110000)
            account_row = next(x for x in payload["market_structure"] if x["trader_group"] == "top_trader" and x["structure_type"] == "account_ratio" and x["interval"] == "15m")
            self.assertAlmostEqual(account_row["metadata"]["baseline_long_ratio"], 0.6)
            self.assertAlmostEqual(account_row["metadata"]["baseline_short_ratio"], 0.4)
            self.assertAlmostEqual(payload["taker_flow"][0]["volume_delta"], 4.0)


    def _minimal_global_bundle(self, count=33, gap_at=None):
        rows = []
        end = 1_800_000_000_000
        for i in range(count):
            offset = count - 1 - i
            ts = end - offset * 900000
            if gap_at is not None and i >= gap_at:
                ts += 60000
            rows.append({
                "timestamp": ts, "period": "15m", "longAccount": "0.7",
                "shortAccount": "0.3", "longShortRatio": "2.3333"
            })
        return {"files": {"global_account_ratio.json": {"data": rows}}}

    def test_global_account_ratio_requires_33_15m_records_for_8h(self):
        from sol_market.providers.qwenpaw import _series, _window_pair, FIFTEEN_MINUTES_MS
        rows = _series(self._minimal_global_bundle(32), "global_account_ratio.json", period="15m")
        with self.assertRaisesRegex(ValueError, "requires 33 records"):
            _window_pair(rows, "global_account_ratio.json", "8h", 32, FIFTEEN_MINUTES_MS)

    def test_global_account_ratio_rejects_non_contiguous_15m_records(self):
        from sol_market.providers.qwenpaw import _series, _window_pair, FIFTEEN_MINUTES_MS
        rows = _series(self._minimal_global_bundle(33, gap_at=20), "global_account_ratio.json", period="15m")
        with self.assertRaisesRegex(ValueError, "timestamp gap or duplicate"):
            _window_pair(rows, "global_account_ratio.json", "8h", 32, FIFTEEN_MINUTES_MS)

    def test_missing_global_account_ratio_dataset_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            datasets = {name: {"status": "ok"} for name in (
                "klines", "open_interest", "taker_flow", "top_trader_accounts",
                "top_trader_positions", "orderbook", "mark_premium_funding"
            )}
            self._write(root, "manifest.json", {
                "schema_version": 1, "status": "completed", "symbol": "SOLUSDT",
                "collected_at": "2026-12-17T08:00:00+00:00", "datasets": datasets
            })
            with self.assertRaisesRegex(ValueError, "manifest is missing datasets: global_account_ratio"):
                load_bundle(root)

    def test_incomplete_manifest_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "manifest.json").write_text(json.dumps({
                "status": "partial", "symbol": "SOLUSDT", "datasets": {}
            }), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not a completed"):
                load_bundle(root)


if __name__ == "__main__":
    unittest.main()
