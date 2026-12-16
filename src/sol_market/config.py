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

    def missing_for_full_analysis(self) -> list[str]:
        missing: list[str] = []
        if not self.supabase_url:
            missing.append("SUPABASE_URL")
        if not self.supabase_service_role_key:
            missing.append("SUPABASE_SERVICE_ROLE_KEY")
        if not self.market_data_gateway_url:
            missing.append("MARKET_DATA_GATEWAY_URL")
        if not self.market_data_gateway_token:
            missing.append("MARKET_DATA_GATEWAY_TOKEN")
        if not self.whale_data_gateway_url:
            missing.append("WHALE_DATA_GATEWAY_URL")
        if not self.whale_data_gateway_token:
            missing.append("WHALE_DATA_GATEWAY_TOKEN")
        return missing
