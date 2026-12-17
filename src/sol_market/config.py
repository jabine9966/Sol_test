"""Runtime configuration. Secrets are read only from environment variables."""
from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

@dataclass(frozen=True)
class Settings:
    symbol: str = os.getenv("MARKET_SYMBOL", "SOLUSDT")
    snapshot_dir: str = os.getenv("BINANCE_SNAPSHOT_DIR", str(ROOT / "data" / "binance" / "latest"))
    supabase_url: str = os.getenv("SUPABASE_URL", "").rstrip("/")
    supabase_service_role_key: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
    whale_data_gateway_url: str = os.getenv("WHALE_DATA_GATEWAY_URL", "").rstrip("/")
    whale_data_gateway_token: str = os.getenv("WHALE_DATA_GATEWAY_TOKEN", "")

    def missing_for_task(self, task_type: str) -> list[str]:
        required = ["SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"]
        if task_type == "whale_scan":
            required += ["WHALE_DATA_GATEWAY_URL", "WHALE_DATA_GATEWAY_TOKEN"]
        values = {
            "SUPABASE_URL": self.supabase_url,
            "SUPABASE_SERVICE_ROLE_KEY": self.supabase_service_role_key,
            "WHALE_DATA_GATEWAY_URL": self.whale_data_gateway_url,
            "WHALE_DATA_GATEWAY_TOKEN": self.whale_data_gateway_token,
        }
        return [name for name in required if not values[name]]
