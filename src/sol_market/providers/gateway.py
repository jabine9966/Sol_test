"""HTTP adapters for the user's self-hosted market and whale data gateways."""
from __future__ import annotations
from urllib.parse import urljoin
from sol_market.http import JsonHttpClient

class MarketDataGateway:
    def __init__(self, base_url: str, token: str):
        if not base_url.startswith("https://"):
            raise ValueError("market data gateway must use HTTPS")
        self.base = base_url.rstrip("/") + "/"
        self.http = JsonHttpClient(token=token, min_interval_seconds=1.0, retries=4)

    def snapshot(self, symbol: str = "SOLUSDT") -> dict:
        data = self.http.get(urljoin(self.base, "v1/sol/perpetual/snapshot"), {
            "symbol": symbol,
            "timeframes": "5m,15m,30m,1h,2h,4h",
        })
        if not isinstance(data, dict):
            raise ValueError("market gateway response must be a JSON object")
        required = {"as_of", "candles", "source_status"}
        missing = sorted(required - data.keys())
        if missing:
            raise ValueError("market gateway response missing: " + ", ".join(missing))
        if not isinstance(data["candles"], dict) or not data["candles"]:
            raise ValueError("market gateway returned no candle timeframes")
        return data


class WhaleDataGateway:
    def __init__(self, base_url: str, token: str):
        if not base_url.startswith("https://"):
            raise ValueError("whale data gateway must use HTTPS")
        self.base = base_url.rstrip("/") + "/"
        self.http = JsonHttpClient(token=token, min_interval_seconds=1.0, retries=4)

    def positions(self) -> dict:
        data = self.http.get(urljoin(self.base, "v1/sol/perpetual/whales"), {
            "min_notional_usd": "500000",
            "exchanges": "binance,hyperliquid,bybit,okx",
            "windows": "15m,2h,4h,8h",
        })
        if not isinstance(data, dict) or not isinstance(data.get("positions"), list):
            raise ValueError("whale gateway response must contain a positions array")
        # Strict threshold: exactly 500,000 USD is excluded.
        data["positions"] = [
            p for p in data["positions"]
            if float(p.get("notional_usd", 0)) > 500000
            and p.get("position_side") in {"LONG", "SHORT"}
        ]
        return data
