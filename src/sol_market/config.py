"""Runtime configuration. Secrets are read only from environment variables."""
from __future__ import annotations
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Settings:
    symbol: str = os.getenv("MARKET_SYMBOL", "SOLUSDT")
    supabase_url: str = os.getenv("SUPABASE_URL", "").rstrip("/")
    supabase_service_role_key: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    market_data_gateway_url: str = os.getenv("MARKET_DATA_GATEWAY_URL", "").rstrip("/")
    market_data_gateway_token: str = os.getenv("MARKET_DATA_GATEWAY_TOKEN", "")
    whale_data_gateway_url: str = os.getenv("WHALE_DATA_GATEWAY_URL", "").rstrip("/")
    whale_data_gateway_token: str = os.getenv("WHALE_DATA_GATEWAY_TOKEN", "")

    def missing_for_task(self, task_type: str) -> list[str]:
        required = ["SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"]
        if task_type in {"full_analysis", "data_refresh"}:
            required += ["MARKET_DATA_GATEWAY_URL", "MARKET_DATA_GATEWAY_TOKEN"]
        if task_type in {"full_analysis", "whale_scan"}:
            required += ["WHALE_DATA_GATEWAY_URL", "WHALE_DATA_GATEWAY_TOKEN"]
        values = {
            "SUPABASE_URL": self.supabase_url,
            "SUPABASE_SERVICE_ROLE_KEY": self.supabase_service_role_key,
            "MARKET_DATA_GATEWAY_URL": self.market_data_gateway_url,
            "MARKET_DATA_GATEWAY_TOKEN": self.market_data_gateway_token,
            "WHALE_DATA_GATEWAY_URL": self.whale_data_gateway_url,
            "WHALE_DATA_GATEWAY_TOKEN": self.whale_data_gateway_token,
        }
        return [name for name in required if not values[name]]
