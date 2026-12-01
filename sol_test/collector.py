"""Centralized, conservative OKX public-data collector.

Strategy plugins must not make exchange requests. All downloads are serialized
through a persistent cross-process pacing guard with retry and circuit-breaker
protection. This module uses public GET endpoints only; no credentials or orders.
"""
from __future__ import annotations
import json
import random
import time
import urllib.parse
import urllib.request
import urllib.error
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from .config import BASE_URL, INSTRUMENT_ID, TIMEFRAMES, COLLECTOR
from .storage import read_cache, read_json, write_cache, ensure_dirs
from .rate_guard import wait_and_reserve, open_circuit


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
        self._consecutive_errors = 0

    def _wait_for_budget(self, bucket: str, min_interval: float) -> None:
        wait_and_reserve(bucket, COLLECTOR.global_min_interval_seconds, min_interval)

    @staticmethod
    def _audit(endpoint: str, bucket: str, attempt: int, status: str,
               elapsed_ms: float, error: str | None = None) -> None:
        ensure_dirs()
        path = Path(__file__).resolve().parent.parent / "data" / "tmp" / "request_audit.jsonl"
        item = {"at_ms": int(time.time() * 1000), "endpoint": endpoint, "bucket": bucket,
                "attempt": attempt, "status": status, "elapsed_ms": round(elapsed_ms, 2)}
        if error:
            item["error"] = error
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    def _request(self, path: str, params: dict[str, str], bucket: str,
                 min_interval: float) -> list[dict[str, Any]]:
        url = f"{BASE_URL}{path}?{urllib.parse.urlencode(params)}"
        for attempt in range(COLLECTOR.max_retries + 1):
            self._wait_for_budget(bucket, min_interval)
            req = urllib.request.Request(url, headers={"User-Agent": "Sol_test-research/0.1", "Accept": "application/json"})
            self.stats.requests += 1
            retryable = False
            started = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=COLLECTOR.timeout_seconds) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                elapsed = (time.monotonic() - started) * 1000
                code = str(payload.get("code", ""))
                if code == "0":
                    data = payload.get("data", [])
                    if not isinstance(data, list):
                        raise CollectorError("Unexpected API data shape")
                    self._audit(path, bucket, attempt + 1, "success", elapsed)
                    self._consecutive_errors = 0
                    return data
                if code == "50011":
                    msg = f"OKX rate-limit 50011: {payload.get('msg', '')}"
                    self.stats.last_error = msg
                    self._audit(path, bucket, attempt + 1, "rate_limited", elapsed, msg)
                    open_circuit(COLLECTOR.rate_limit_cooldown_seconds)
                    raise RateLimitError(msg)
                raise CollectorError(f"OKX API error {code}: {payload.get('msg', '')}")
            except RateLimitError:
                raise
            except urllib.error.HTTPError as exc:
                elapsed = (time.monotonic() - started) * 1000
                msg = f"HTTP {exc.code}: {exc.reason}"
                self._audit(path, bucket, attempt + 1, "http_error", elapsed, msg)
                if exc.code == 429:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        cooldown = max(COLLECTOR.rate_limit_cooldown_seconds, float(retry_after or 0))
                    except ValueError:
                        cooldown = COLLECTOR.rate_limit_cooldown_seconds
                    self.stats.last_error = msg
                    open_circuit(cooldown)
                    raise RateLimitError(msg) from exc
                retryable = exc.code >= 500
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                elapsed = (time.monotonic() - started) * 1000
                msg = f"{type(exc).__name__}: {exc}"
                self._audit(path, bucket, attempt + 1, "network_or_parse_error", elapsed, msg)
                retryable = True
            except CollectorError as exc:
                elapsed = (time.monotonic() - started) * 1000
                msg = str(exc)
                self._audit(path, bucket, attempt + 1, "api_error", elapsed, msg)
                retryable = False
            self.stats.last_error = msg
            self.stats.failures += 1
            self._consecutive_errors += 1
            if self._consecutive_errors >= COLLECTOR.circuit_breaker_error_threshold:
                open_circuit(COLLECTOR.circuit_breaker_cooldown_seconds)
                raise CollectorError(f"Circuit breaker opened: {msg}")
            if not retryable or attempt >= COLLECTOR.max_retries:
                raise CollectorError(msg)
            self.stats.retries += 1
            delay = min(COLLECTOR.retry_cap_seconds, COLLECTOR.retry_base_seconds * (2 ** attempt))
            time.sleep(delay + random.uniform(0.0, min(1.0, delay * 0.25)))
        raise CollectorError("Request retries exhausted")

    @staticmethod
    def _normalize_candles(rows: list[list[str]]) -> list[dict[str, Any]]:
        # OKX returns newest first; internal cache is chronological.
        out = []
        for r in rows:
            if len(r) < 9:
                continue
            try:
                out.append({"ts": int(r[0]), "open": float(r[1]), "high": float(r[2]),
                            "low": float(r[3]), "close": float(r[4]), "volume": float(r[5]),
                            "volume_ccy": float(r[6]), "volume_quote": float(r[7]),
                            "confirmed": str(r[8]) == "1"})
            except (TypeError, ValueError):
                continue
        return sorted(out, key=lambda x: x["ts"])

    @staticmethod
    def _tf_ms(timeframe: str) -> int:
        return {"5m": 300_000, "15m": 900_000, "30m": 1_800_000,
                "1H": 3_600_000, "2H": 7_200_000}[timeframe]

    def fetch_candles(self, timeframe: str, refresh: bool = False) -> list[dict[str, Any]]:
        if timeframe not in TIMEFRAMES:
            raise ValueError(f"Unsupported timeframe: {timeframe}")
        key = f"candles_{INSTRUMENT_ID}_{timeframe}"
        cache_path = Path(__file__).resolve().parent.parent / "data" / "tmp" / f"{key}.json"
        cached_payload = read_json(cache_path)
        cached = cached_payload.get("data") if isinstance(cached_payload, dict) else None
        saved_at = float(cached_payload.get("saved_at", 0)) if isinstance(cached_payload, dict) else 0
        if not refresh and isinstance(cached, list):
            if time.time() - saved_at <= COLLECTOR.cache_ttl_seconds:
                self.stats.cache_hits += 1
                return cached
            # Incremental pull after the latest locally stored bar.
            last_ts = int(cached[-1]["ts"]) if cached else 0
            if last_ts:
                rows = self._request("/api/v5/market/candles", {
                    "instId": INSTRUMENT_ID, "bar": timeframe, "before": str(last_ts - 1),
                    "limit": str(COLLECTOR.candle_limit)
                }, bucket="market-candles-ip", min_interval=COLLECTOR.candle_min_interval_seconds)
                newer = [c for c in self._normalize_candles(rows) if int(c["ts"]) >= last_ts]
                if newer:
                    merged = {int(c["ts"]): c for c in cached}
                    merged.update({int(c["ts"]): c for c in newer})
                    combined = sorted(merged.values(), key=lambda c: int(c["ts"]))[-300:]
                    expected = self._tf_ms(timeframe)
                    if len(combined) > 1 and int(combined[-1]["ts"]) - int(combined[-2]["ts"]) > expected * 1.5:
                        # Fall back once to a full recent window if incremental data has a gap.
                        full_rows = self._request("/api/v5/market/candles", {
                            "instId": INSTRUMENT_ID, "bar": timeframe, "limit": str(COLLECTOR.candle_limit)
                        }, bucket="market-candles-ip", min_interval=COLLECTOR.candle_min_interval_seconds)
                        full = self._normalize_candles(full_rows)
                        if full:
                            write_cache(key, full)
                            return full
                    write_cache(key, combined)
                    return combined
        rows = self._request("/api/v5/market/candles", {
            "instId": INSTRUMENT_ID, "bar": timeframe, "limit": str(COLLECTOR.candle_limit)
        }, bucket="market-candles-ip", min_interval=COLLECTOR.candle_min_interval_seconds)
        normalized = self._normalize_candles(rows)
        if not normalized:
            raise CollectorError(f"No valid candles returned for {timeframe}")
        write_cache(key, normalized)
        return normalized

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


    def fetch_rubik_series(self, name: str, path: str, params: dict[str, str], refresh: bool = False) -> dict[str, Any]:
        """Fetch public OKX Rubik historical series; failures are isolated per dataset."""
        key = f"rubik_{name}_{INSTRUMENT_ID}"
        if not refresh:
            cached = read_cache(key, max_age_seconds=300)
            if cached is not None:
                self.stats.cache_hits += 1
                return {"status": "ok", "data": cached, "source": path, "cached": True}
        try:
            data = self._request(path, params, bucket="rubik-statistics-ip", min_interval=2.0)
            write_cache(key, data)
            return {"status": "ok", "data": data, "source": path, "cached": False}
        except Exception as exc:
            self.stats.failures += 1
            return {"status": "unavailable", "data": [], "source": path,
                    "error": f"{type(exc).__name__}: {exc}"}

    def collect_rubik_snapshot(self, refresh: bool = False) -> dict[str, Any]:
        """Collect historical derivatives series through public Rubik endpoints."""
        ccy = INSTRUMENT_ID.split("-")[0]
        common = {"period": "5m"}
        datasets = {
            "taker_volume": self.fetch_rubik_series("taker_volume", "/api/v5/rubik/stat/taker-volume-contract",
                {"instId": INSTRUMENT_ID, "unit": "2", **common}, refresh),
            "long_short_accounts": self.fetch_rubik_series("long_short_accounts", "/api/v5/rubik/stat/contracts/long-short-account-ratio-contract",
                {"instId": INSTRUMENT_ID, **common}, refresh),
            "top_trader_accounts": self.fetch_rubik_series("top_trader_accounts", "/api/v5/rubik/stat/contracts/long-short-account-ratio-contract-top-trader",
                {"instId": INSTRUMENT_ID, **common}, refresh),
            "top_trader_positions": self.fetch_rubik_series("top_trader_positions", "/api/v5/rubik/stat/contracts/long-short-position-ratio-contract-top-trader",
                {"instId": INSTRUMENT_ID, **common}, refresh),
            "open_interest_history": self.fetch_rubik_series("open_interest_history", "/api/v5/rubik/stat/contracts/open-interest-history",
                {"instId": INSTRUMENT_ID, **common}, refresh),
        }
        return datasets

    def collect_snapshot(self, refresh: bool = False) -> dict[str, Any]:
        """5m monitoring candles first, followed by strategy/context bars."""
        datasets: dict[str, Any] = {"candles": {}}
        for tf in TIMEFRAMES:  # configured with 5m first
            datasets["candles"][tf] = self.fetch_candles(tf, refresh=refresh)
        datasets["funding_rate"] = self.fetch_funding_rate(refresh=refresh)
        datasets["open_interest"] = self.fetch_open_interest(refresh=refresh)
        datasets["ticker"] = self.fetch_ticker(refresh=refresh)
        datasets["rubik"] = self.collect_rubik_snapshot(refresh=refresh)
        return datasets
