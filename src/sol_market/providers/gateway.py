"""HTTP adapters for the user's self-hosted market and whale data gateways."""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlparse

from sol_market.http import JsonHttpClient

MARKET_PATH = "/v1/sol/market"
CANDLE_TIMEFRAMES = ("5m", "15m", "30m", "1h", "2h", "4h")
FLOW_WINDOWS = {"5m": 1, "15m": 3, "30m": 6, "1h": 12, "2h": 24, "4h": 48, "8h": 96}


def _iso_ms(value) -> str:
    return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc).isoformat()


class MarketDataGateway:
    """Adapter for the aggregated Binance USD-M Futures snapshot Worker."""

    def __init__(self, base_url: str, token: str):
        if not base_url.startswith("https://"):
            raise ValueError("market data gateway must use HTTPS")
        parsed = urlparse(base_url)
        path = parsed.path.rstrip("/")
        old_path = "/v1/sol/market"
        new_path = "/v1/sol/perpetual/snapshot"
        if path.endswith(new_path):
            self.endpoint = base_url.rstrip("/")
        elif path.endswith(old_path):
            self.endpoint = base_url.rstrip("/")[:-len(old_path)] + new_path
        else:
            self.endpoint = base_url.rstrip("/") + new_path
        self.http = JsonHttpClient(token=token, min_interval_seconds=1.0, retries=4)

    def snapshot(self, symbol: str = "SOLUSDT") -> dict:
        if symbol != "SOLUSDT":
            raise ValueError("deployed market gateway currently supports SOLUSDT only")
        data = self.http.get(self.endpoint, {
            "symbol": symbol,
            "timeframes": ",".join(CANDLE_TIMEFRAMES),
        })
        if not isinstance(data, dict) or data.get("ok") is not True:
            reason = (data.get("message") or data.get("error")) if isinstance(data, dict) else "invalid JSON response"
            raise ValueError(f"market gateway returned an unhealthy response: {reason}")
        if data.get("symbol") != symbol:
            raise ValueError("market gateway returned an unexpected symbol")
        as_of = data.get("as_of")
        if not isinstance(as_of, str) or not as_of:
            raise ValueError("market gateway response is missing as_of")
        raw_candles = data.get("candles")
        if not isinstance(raw_candles, dict):
            raise ValueError("market gateway response is missing candles")
        candles = {}
        for timeframe in CANDLE_TIMEFRAMES:
            items = raw_candles.get(timeframe)
            if not isinstance(items, list) or not items:
                raise ValueError(f"market gateway returned no {timeframe} candles")
            candles[timeframe] = [{
                "source": "binance", "exchange": "binance", "symbol": symbol,
                "open_time": item["open_time"], "close_time": item["close_time"],
                "open": item["open"], "high": item["high"], "low": item["low"], "close": item["close"],
                "volume": item.get("volume"), "quote_volume": item.get("quote_volume"),
                "trade_count": item.get("trades", item.get("trade_count")),
            } for item in items]
        open_interest = data.get("open_interest")
        taker_flow = data.get("taker_flow")
        if not isinstance(open_interest, list) or not open_interest:
            raise ValueError("market gateway returned no open-interest records")
        if not isinstance(taker_flow, list) or not taker_flow:
            raise ValueError("market gateway returned no taker-flow records")
        if not isinstance(data.get("source_status"), dict):
            raise ValueError("market gateway response is missing source_status")
        return {
            "as_of": as_of,
            "candles": candles,
            "open_interest": open_interest,
            "taker_flow": taker_flow,
            "market_structure": data.get("market_structure") or [],
            "funding": data.get("funding") or [],
            "liquidations": data.get("liquidations") or [],
            "source_status": data["source_status"],
        }


class WhaleDataGateway:
    def __init__(self, base_url: str, token: str):
        if not base_url.startswith("https://"):
            raise ValueError("whale data gateway must use HTTPS")
        from urllib.parse import urlparse
        path = urlparse(base_url).path.rstrip("/")
        whale_path = "/v1/sol/perpetual/whales"
        self.endpoint = base_url.rstrip("/") if path.endswith(whale_path) else base_url.rstrip("/") + whale_path
        self.http = JsonHttpClient(token=token, min_interval_seconds=1.0, retries=4)

    def positions(self) -> dict:
        data = self.http.get(self.endpoint, {
            "min_notional_usd": "500000",
            "exchanges": "binance,hyperliquid,bybit,okx",
            "windows": "15m,2h,4h,8h",
        })
        if not isinstance(data, dict) or not isinstance(data.get("positions"), list):
            raise ValueError("whale gateway response must contain a positions array")
        normalized = []
        for original in data["positions"]:
            p = dict(original)
            p.setdefault("source", "traderspy")
            p.setdefault("position_size", p.get("size"))
            p.setdefault("account_label", p.get("account_name"))
            if float(p.get("notional_usd", 0)) > 500000 and p.get("position_side") in {"LONG", "SHORT"}:
                normalized.append(p)
        data["positions"] = normalized
        return data

    def closed_positions(self, since: str, offset: int = 0) -> dict:
        data = self.http.get(self.endpoint.rsplit("/whales", 1)[0] + "/closed-whales", {
            "since": since, "offset": str(offset), "min_notional_usd": "500000",
            "exchanges": "binance,hyperliquid,bybit,okx",
        })
        if not isinstance(data, dict) or not isinstance(data.get("positions"), list):
            raise ValueError("closed-whale gateway response must contain a positions array")
        if data.get("record_type") != "closed_position_record_not_individual_fills":
            raise ValueError("closed-whale gateway returned an unexpected record type")
        return data
