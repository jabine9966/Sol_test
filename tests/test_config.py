import unittest
from sol_market.config import Settings


class ConfigTests(unittest.TestCase):
    def test_whale_scan_requires_traderspy_gateway(self):
        settings = Settings(
            supabase_url="https://db.example",
            supabase_service_role_key="secret",
            whale_data_gateway_url="https://whales.example",
            whale_data_gateway_token="token",
        )
        self.assertEqual(settings.missing_for_task("whale_scan"), [])

    def test_market_tasks_use_qwenpaw_snapshot_and_need_no_market_gateway(self):
        settings = Settings(
            supabase_url="https://db.example",
            supabase_service_role_key="secret",
        )
        self.assertEqual(settings.missing_for_task("data_refresh"), [])
        self.assertEqual(settings.missing_for_task("full_analysis"), [])
        self.assertEqual(settings.missing_for_task("report_only"), [])

    def test_missing_supabase_secrets_block_market_tasks(self):
        settings = Settings()
        self.assertEqual(
            settings.missing_for_task("full_analysis"),
            ["SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"],
        )


if __name__ == "__main__":
    unittest.main()
