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
    """Adapt the deployed single-interval Binance Worker to the ingestion contract."""

    def __init__(self, base_url: str, token: str):
        if not base_url.startswith("https://"):
            raise ValueError("market data gateway must use HTTPS")
        parsed = urlparse(base_url)
        path = parsed.path.rstrip("/")
        if path.endswith(MARKET_PATH):
            self.endpoint = base_url.rstrip("/")
        else:
            self.endpoint = base_url.rstrip("/") + MARKET_PATH
        self.http = JsonHttpClient(token=token, min_interval_seconds=1.0, retries=4)

    def snapshot(self, symbol: str = "SOLUSDT") -> dict:
        if symbol != "SOLUSDT":
            raise ValueError("deployed market gateway currently supports SOLUSDT only")

        raw_by_tf = {}
        as_of = None
        market = None
        for timeframe in CANDLE_TIMEFRAMES:
            payload = self.http.get(self.endpoint, {"interval": timeframe})
            if not isinstance(payload, dict) or payload.get("ok") is not True:
                reason = payload.get("message") or payload.get("error") if isinstance(payload, dict) else "invalid JSON response"
                raise ValueError(f"market gateway {timeframe} response is unhealthy: {reason}")
            if payload.get("symbol") != symbol or not isinstance(payload.get("candles"), list):
                raise ValueError(f"market gateway returned invalid {timeframe} payload")
            as_of = payload.get("fetched_at") or as_of
            market = payload.get("market") or market
            raw_by_tf[timeframe] = payload["candles"]

        as_of_dt = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        candles = {}
        for timeframe, items in raw_by_tf.items():
            rows = []
            for item in items:
                close_dt = datetime.fromtimestamp(int(item["close_time"]) / 1000, tz=timezone.utc)
                if close_dt > as_of_dt:
                    continue
                rows.append({
                    "source": "binance", "exchange": "binance", "symbol": symbol,
                    "open_time": _iso_ms(item["open_time"]), "close_time": close_dt.isoformat(),
                    "open": item["open"], "high": item["high"], "low": item["low"], "close": item["close"],
                    "volume": item.get("volume"), "quote_volume": item.get("quote_volume"),
                    "trade_count": item.get("trades"),
                })
            if not rows:
                raise ValueError(f"market gateway returned no closed {timeframe} candles")
            candles[timeframe] = rows

        if not isinstance(market, dict):
            raise ValueError("market gateway response is missing market metrics")
        oi_contracts = float(market["open_interest_contracts"])
        mark_price = float(market["mark_price"])
        open_interest = [{
            "source": "binance", "exchange": "binance", "symbol": symbol,
            "interval": "5m", "captured_at": as_of,
            "oi_contracts": oi_contracts, "oi_usd": oi_contracts * mark_price,
            "metadata": {"observation": "current_snapshot", "mark_price": mark_price},
        }]

        base_bars = raw_by_tf["5m"]
        closed_5m = [
            x for x in base_bars
            if datetime.fromtimestamp(int(x["close_time"]) / 1000, tz=timezone.utc) <= as_of_dt
        ]
        taker_flow = []
        for window, count in FLOW_WINDOWS.items():
            sample = closed_5m[-count:]
            if len(sample) < count:
                continue
            buy = sum(float(x.get("taker_buy_base_volume") or 0) for x in sample)
            total = sum(float(x.get("volume") or 0) for x in sample)
            sell = max(0.0, total - buy)
            taker_flow.append({
                "source": "binance", "exchange": "binance", "symbol": symbol,
                "interval": window, "captured_at": as_of,
                "taker_buy_volume": buy, "taker_sell_volume": sell,
                "volume_delta": buy - sell, "cvd_value": buy - sell,
                "metadata": {"method": "sum_of_5m_kline_taker_buy_base_volume", "bars": len(sample)},
            })

        funding = [{
            "source": "binance", "exchange": "binance", "symbol": symbol,
            "funding_rate": float(market["funding_rate"]),
            "next_funding_time": _iso_ms(market["next_funding_time"]) if market.get("next_funding_time") else None,
            "captured_at": as_of, "metadata": {"mark_price": mark_price},
        }]
        return {
            "as_of": as_of,
            "candles": candles,
            "open_interest": open_interest,
            "taker_flow": taker_flow,
            "market_structure": [],
            "funding": funding,
            "liquidations": [],
            "source_status": {"binance": {"status": "ok", "updated_at": as_of}},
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
