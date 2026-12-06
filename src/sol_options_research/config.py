from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    base_url: str = "https://eapi.binance.com"
    database_path: Path = Path("data/sol_options.sqlite3")
    timeout_seconds: float = 15.0
    max_retries: int = 4
    min_request_interval_seconds: float = 0.25
    max_symbols_per_run: int = 120
    initial_backfill_hours: int = 24
    order_book_depth: int = 20
    api_key: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            base_url=os.getenv("BINANCE_OPTIONS_BASE_URL", "https://eapi.binance.com").rstrip("/"),
            database_path=Path(os.getenv("DATABASE_PATH", "data/sol_options.sqlite3")),
            timeout_seconds=float(os.getenv("REQUEST_TIMEOUT_SECONDS", "15")),
            max_retries=max(1, int(os.getenv("MAX_RETRIES", "4"))),
            min_request_interval_seconds=max(0.0, float(os.getenv("MIN_REQUEST_INTERVAL_SECONDS", "0.25"))),
            max_symbols_per_run=max(1, int(os.getenv("MAX_SYMBOLS_PER_RUN", "120"))),
            initial_backfill_hours=max(1, int(os.getenv("INITIAL_BACKFILL_HOURS", "24"))),
            order_book_depth=int(os.getenv("ORDER_BOOK_DEPTH", "20")),
            api_key=os.getenv("BINANCE_API_KEY") or None,
        )
