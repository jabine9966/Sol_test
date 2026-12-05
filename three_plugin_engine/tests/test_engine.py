import unittest

from three_plugin_engine.engine import (
    WEIGHTS, calculate_position, filter_closed_klines, final_decision,
    hard_vetoes, score_direction, validate_contract, validate_freshness,
    validate_kline_sequence, validate_source_labels, validate_traderspy_alignment,
)


class EngineTests(unittest.TestCase):
    def test_weights_sum_to_100(self):
        self.assertEqual(sum(WEIGHTS.values()), 100)

    def test_score_requires_all_dimensions(self):
        with self.assertRaises(ValueError):
            score_direction({"higher_timeframe_trend_4h_1h": 20})

    def test_contract_identity(self):
        contract = {
            "symbol": "SOLUSDT", "contractType": "PERPETUAL", "status": "TRADING",
            "baseAsset": "SOL", "quoteAsset": "USDT", "marginAsset": "USDT",
        }
        self.assertEqual(validate_contract(contract), [])
        contract["quoteAsset"] = "USD"
        self.assertTrue(validate_contract(contract))

    def test_freshness_fails_closed(self):
        self.assertEqual(validate_freshness(10_000, 9_500, 9_000), [])
        self.assertTrue(validate_freshness(10_000, None, 9_000))
        self.assertTrue(validate_freshness(10_000, 1_000, 9_000))

    def test_open_candle_is_excluded(self):
        rows = [
            [0, "1", "2", "0.5", "1.5", "10", 299_999],
            [300_000, "1.5", "2", "1", "1.8", "10", 599_999],
            [600_000, "1.8", "2", "1.5", "1.9", "10", 899_999],
        ]
        closed = filter_closed_klines(rows, 750_000)
        self.assertEqual(len(closed), 2)

    def test_kline_gap_detected(self):
        rows = [[0, "1", "2", "0.5", "1.5", "10", 299_999],
                [600_000, "1.5", "2", "1", "1.8", "10", 899_999]]
        self.assertTrue(validate_kline_sequence(rows, 300_000))

    def test_traderspy_alignment(self):
        bins = {
            "4h": [[100, "1", "2", "0.5", "1.5", "10", 200]],
            "1h": [[300, "1", "2", "0.5", "1.6", "10", 400]],
            "15m": [[500, "1", "2", "0.5", "1.7", "10", 600]],
        }
        ts = {
            "4h": {"lastCandleOpenTime": 100, "price": 1.5},
            "1h": {"lastCandleOpenTime": 300, "price": 1.6},
            "15m": {"lastCandleOpenTime": 500, "price": 1.7},
        }
        self.assertEqual(validate_traderspy_alignment(bins, ts), [])

    def test_source_labels_reject_non_binance(self):
        self.assertEqual(validate_source_labels(
            {"source": "binance_futures"}, [{"source": "binance"}]), [])
        self.assertTrue(validate_source_labels(
            {"source": "okx"}, [{"source": "binance"}]))

    def test_risk_includes_costs_and_rounds_down(self):
        plan = calculate_position(entry=100, stop=98, target=104, side="long",
                                  leverage=5, quantity_step=0.01)
        self.assertTrue(plan["risk_within_budget"])
        self.assertTrue(plan["leverage_within_limit"])
        self.assertTrue(round(plan["quantity"] / 0.01, 8).is_integer())
        self.assertGreater(plan["net_reward_risk_ratio"], 1.5)

    def test_risk_plan_rejects_excess_leverage(self):
        with self.assertRaises(ValueError):
            calculate_position(entry=100, stop=98, target=104, side="long",
                               leverage=11)

    def test_hard_veto_missing_fields_fails_closed(self):
        vetoes = hard_vetoes({"market_data_fresh": True})
        self.assertIn("contract_identity_unverified", vetoes)
        self.assertIn("liquidation_safety_unverified_or_insufficient", vetoes)

    def test_only_one_side_can_be_selected(self):
        self.assertEqual(final_decision(82, 75, [], ["rr_fail"]), "LONG")
        self.assertEqual(final_decision(82, 81, [], []), "WAIT")
        self.assertEqual(final_decision(60, 65, [], []), "WAIT")


if __name__ == "__main__":
    unittest.main()
