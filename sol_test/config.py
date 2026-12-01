"""Central configuration. Defaults intentionally use public market-data endpoints only."""
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "data"
TEMP_DATA_DIR = DATA_ROOT / "tmp"
SIGNAL_STATE_DIR = DATA_ROOT / "signals"
REPORT_PATH = ROOT / "README.md"
REPORT_CHART_DIR = ROOT / "data" / "report"
OPEN_INTEREST_CHART_PATH = REPORT_CHART_DIR / "open_interest_change.svg"
TAKER_NET_CHART_PATH = REPORT_CHART_DIR / "taker_net_volume_change.svg"

TIMEFRAMES = ("5m", "15m", "30m", "1H", "2H")
STRATEGY_TIMEFRAMES = ("15m", "30m")
MONITOR_TIMEFRAME = "5m"
INSTRUMENT_ID = "SOL-USDT-SWAP"
BASE_URL = "https://www.okx.com"

@dataclass(frozen=True)
class CollectorSettings:
    # Official public limits are endpoint-specific/IP-based:
    # candles 40 requests/2s; ticker 20/2s; funding 10/2s; open interest 20/2s.
    # These settings deliberately pace far below the documented ceilings.
    global_min_interval_seconds: float = 1.2
    candle_min_interval_seconds: float = 1.5
    funding_min_interval_seconds: float = 2.5
    open_interest_min_interval_seconds: float = 2.5
    ticker_min_interval_seconds: float = 2.5
    timeout_seconds: float = 12.0
    max_retries: int = 2
    retry_base_seconds: float = 2.0
    retry_cap_seconds: float = 20.0
    rate_limit_cooldown_seconds: float = 60.0
    circuit_breaker_error_threshold: int = 4
    circuit_breaker_cooldown_seconds: float = 120.0
    cache_ttl_seconds: int = 60
    temp_file_ttl_hours: int = 24
    candle_limit: int = 200
COLLECTOR = CollectorSettings()
