"""Conservative, centralized OKX public-market data collector.

All strategy plugins must consume cached datasets and must not make API calls.
Requests are serialized with a global spacing guard, endpoint-specific cooldowns,
retry backoff, and a circuit-breaker cooldown. The collector uses public GET APIs
only and sends no credentials or order-related requests.
"""
from __future__ import annotations
import json
import random
import time
import urllib.parse
import urllib.request
import urllib.error
from dataclasses import dataclass
from typing import Any
from .config import BASE_URL, INSTRUMENT_ID, TIMEFRAMES, COLLECTOR
from .storage import read_cache, write_cache


class CollectorError(RuntimeError):
    pass


class RateLimitError(CollectorError):
    pass


@dataclass
class CollectorStats:
    requests: int = 0
    cache_hits: int = 0
    retries: int = 0
    failures: int = 0
    last_error: str | None = None


class OKXCollector:
    def __init__(self) -> None:
        self.stats = CollectorStats()
        self._last_request = 0.0
        self._last_by_bucket: dict[str, float] = {}
        self._consecutive_errors = 0
        self._circuit_open_until = 0.0

    def _wait_for_budget(self, bucket: str, min_interval: float) -> None:
        now = time.monotonic()
        if now < self._circuit_open_until:
            raise CollectorError("Collector circuit breaker active; requests paused")
        wait_global = max(0.0, COLLECTOR.global_min_interval_seconds - (now - self._last_request))
        wait_bucket = max(0.0, min_interval - (now - self._last_by_bucket.get(bucket, 0.0)))
        wait = max(wait_global, wait_bucket)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()
        self._last_by_bucket[bucket] = self._last_request

    def _request(self, path: str, params: dict[str, str], bucket: str, min_interval: float) -> list[dict[str, Any]]:
        query = urllib.parse.urlencode(params)
        url = f"{BASE_URL}{path}?{query}"
        for attempt in range(COLLECTOR.max_retries + 1):
            self._wait_for_budget(bucket, min_interval)
            req = urllib.request.Request(url, headers={"User-Agent": "Sol_test-research/0.1", "Accept": "application/json"})
            self.stats.requests += 1
            retryable = False
            try:
                with urllib.request.urlopen(req, timeout=COLLECTOR.timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                code = str(payload.get("code", ""))
                if code == "0":
                    self._consecutive_errors = 0
                    return payload.get("data", [])
                if code == "50011":
                    self._consecutive_errors += 1
                    self.stats.last_error = f"OKX rate limit error 50011: {payload.get('msg', '')}"
                    self._circuit_open_until = time.monotonic() + COLLECTOR.rate_limit_cooldown_seconds
                    raise RateLimitError(self.stats.last_error)
                raise CollectorError(f"OKX API error {code}: {payload.get('msg', '')}")
            except RateLimitError:
                raise
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    self.stats.last_error = "HTTP 429 rate limited"
                    self._circuit_open_until = time.monotonic() + COLLECTOR.rate_limit_cooldown_seconds
                    raise RateLimitError(self.stats.last_error) from exc
                retryable = exc.code >= 500
                message = f"HTTP {exc.code}: {exc.reason}"
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                retryable = True
                message = str(exc)
            except CollectorError as exc:
                retryable = False
                message = str(exc)
            self.stats.last_error = message
            self.stats.failures += 1
            self._consecutive_errors += 1
            if self._consecutive_errors >= COLLECTOR.circuit_breaker_error_threshold:
                self._circuit_open_until = time.monotonic() + COLLECTOR.circuit_breaker_cooldown_seconds
                raise CollectorError(f"Circuit breaker opened after repeated errors: {message}")
            if not retryable or attempt >= COLLECTOR.max_retries:
                raise CollectorError(message)
            self.stats.retries += 1
            delay = min(COLLECTOR.retry_cap_seconds, COLLECTOR.retry_base_seconds * (2 ** attempt))
            time.sleep(delay + random.uniform(0.0, min(1.0, delay * 0.25)))
        raise CollectorError("Request retries exhausted")

    def fetch_candles(self, timeframe: str, refresh: bool = False) -> list[dict[str, Any]]:
        if timeframe not in TIMEFRAMES:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        key = f"candles_{INSTRUMENT_ID}_{timeframe}"
        if not refresh:
            cached = read_cache(key)
            if cached is not None:
                self.stats.cache_hits += 1
                return cached
        rows = self._request("/api/v5/market/candles", {
            "instId": INSTRUMENT_ID, "bar": timeframe, "limit": str(COLLECTOR.candle_limit)
        }, bucket="market-candles-ip", min_interval=COLLECTOR.candle_min_interval_seconds)
        normalized = self._normalize_candles(rows)
        write_cache(key, normalized)
        return normalized

    @staticmethod
    def _normalize_candles(rows: list[list[str]]) -> list[dict[str, Any]]:
        # OKX returns newest first; normalized candles are oldest first.
        out = []
        for r in rows:
            if len(r) < 9:
                continue
            out.append({"ts": int(r[0]), "open": float(r[1]), "high": float(r[2]),
                       "low": float(r[3]), "close": float(r[4]), "volume": float(r[5]),
                       "volume_quote": float(r[6]), "volume_base_quote": float(r[7]),
                       "confirmed": str(r[8]) == "1"})
        return sorted(out, key=lambda x: x["ts"])

    def fetch_funding_rate(self, refresh: bool = False) -> list[dict[str, Any]]:
        key = f"funding_{INSTRUMENT_ID}"
        if not refresh:
            cached = read_cache(key, max_age_seconds=300)
            if cached is not None:
                self.stats.cache_hits += 1
                return cached
        data = self._request("/api/v5/public/funding-rate", {"instId": INSTRUMENT_ID},
                            bucket="public-funding-ip-instrument", min_interval=COLLECTOR.funding_min_interval_seconds)
        write_cache(key, data)
        return data

    def fetch_open_interest(self, refresh: bool = False) -> list[dict[str, Any]]:
        key = f"open_interest_{INSTRUMENT_ID}"
        if not refresh:
            cached = read_cache(key, max_age_seconds=300)
            if cached is not None:
                self.stats.cache_hits += 1
                return cached
        data = self._request("/api/v5/public/open-interest", {"instType": "SWAP", "instId": INSTRUMENT_ID},
                            bucket="public-open-interest-ip-instrument", min_interval=COLLECTOR.open_interest_min_interval_seconds)
        write_cache(key, data)
        return data

    def fetch_ticker(self, refresh: bool = False) -> list[dict[str, Any]]:
        key = f"ticker_{INSTRUMENT_ID}"
        if not refresh:
            cached = read_cache(key, max_age_seconds=30)
            if cached is not None:
                self.stats.cache_hits += 1
                return cached
        data = self._request("/api/v5/market/ticker", {"instId": INSTRUMENT_ID},
                            bucket="market-ticker-ip", min_interval=COLLECTOR.ticker_min_interval_seconds)
        write_cache(key, data)
        return data

    def collect_snapshot(self, refresh: bool = False) -> dict[str, Any]:
        """Sequential, low-frequency fetch. A dataset failure is surfaced, not masked."""
        datasets: dict[str, Any] = {"candles": {}}
        for tf in TIMEFRAMES:
            datasets["candles"][tf] = self.fetch_candles(tf, refresh=refresh)
        datasets["funding_rate"] = self.fetch_funding_rate(refresh=refresh)
        datasets["open_interest"] = self.fetch_open_interest(refresh=refresh)
        datasets["ticker"] = self.fetch_ticker(refresh=refresh)
        return datasets
