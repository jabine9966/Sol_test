import unittest
from sol_market.config import Settings

class ConfigTests(unittest.TestCase):
    def test_whale_scan_does_not_require_market_gateway(self):
        settings = Settings(
            supabase_url="https://db.example",
            supabase_service_role_key="secret",
            whale_data_gateway_url="https://whales.example",
            whale_data_gateway_token="token",
        )
        self.assertEqual(settings.missing_for_task("whale_scan"), [])

    def test_data_refresh_requires_market_gateway_only(self):
        settings = Settings(
            supabase_url="https://db.example",
            supabase_service_role_key="secret",
            market_data_gateway_url="https://market.example",
            market_data_gateway_token="token",
        )
        self.assertEqual(settings.missing_for_task("data_refresh"), [])

if __name__ == "__main__":
    unittest.main()
