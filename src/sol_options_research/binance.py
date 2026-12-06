from __future__ import annotations

import time
from typing import Any

import httpx


class BinanceOptionsClient:
    """Public Binance European Options market-data client.

    Retries are bounded and use exponential backoff. This client never submits orders.
    """

    def __init__(
        self,
        base_url: str,
        timeout: float = 15.0,
        max_retries: int = 4,
        min_interval: float = 0.25,
        api_key: str | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.max_retries = max(1, max_retries)
        self.min_interval = max(0.0, min_interval)
        self._last_request = 0.0
        headers = {"X-MBX-APIKEY": api_key} if api_key else {}
        self.client = httpx.Client(timeout=timeout, headers=headers)

    def close(self) -> None:
        self.client.close()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            elapsed = time.monotonic() - self._last_request
            if elapsed < self.min_interval:
                time.sleep(self.min_interval - elapsed)
            try:
                response = self.client.get(url, params=params or {})
                self._last_request = time.monotonic()
                if response.status_code in (418, 429):
                    retry_after = float(response.headers.get("Retry-After", "1"))
                    time.sleep(max(retry_after, 2 ** attempt))
                    response.raise_for_status()
                response.raise_for_status()
                return response.json()
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                if attempt == self.max_retries - 1:
                    break
                time.sleep(min(2 ** attempt, 12))
        raise RuntimeError(f"Binance API request failed: {path}: {last_error}") from last_error

    def exchange_info(self) -> dict[str, Any]:
        return self._get("/eapi/v1/exchangeInfo")

    def index_price(self, underlying: str = "SOLUSDT") -> dict[str, Any]:
        return self._get("/eapi/v1/index", {"underlying": underlying})

    def mark_prices(self, symbol: str | None = None) -> Any:
        params = {"symbol": symbol} if symbol else {}
        return self._get("/eapi/v1/mark", params)

    def order_book(self, symbol: str, limit: int = 20) -> dict[str, Any]:
        return self._get("/eapi/v1/depth", {"symbol": symbol, "limit": limit})

    def option_klines(
        self, symbol: str, interval: str, start_time: int, end_time: int, limit: int = 500
    ) -> list[list[Any]]:
        return self._get(
            "/eapi/v1/klines",
            {"symbol": symbol, "interval": interval, "startTime": start_time,
             "endTime": end_time, "limit": min(limit, 1500)},
        )

    def historical_trades(self, symbol: str, limit: int = 500, from_id: int | None = None) -> Any:
        params: dict[str, Any] = {"symbol": symbol, "limit": min(limit, 500)}
        if from_id is not None:
            params["fromId"] = from_id
        return self._get("/eapi/v1/historicalTrades", params)

    def open_interest(self, underlying_asset: str, expiration: str) -> Any:
        return self._get(
            "/eapi/v1/openInterest",
            {"underlyingAsset": underlying_asset, "expiration": expiration},
        )

    def ticker_24h(self, symbol: str | None = None) -> Any:
        return self._get("/eapi/v1/ticker", {"symbol": symbol} if symbol else {})

    def exercise_history(self, underlying: str, start_time: int, end_time: int, limit: int = 100) -> Any:
        return self._get(
            "/eapi/v1/exerciseHistory",
            {"underlying": underlying, "startTime": start_time,
             "endTime": end_time, "limit": min(limit, 100)},
        )
