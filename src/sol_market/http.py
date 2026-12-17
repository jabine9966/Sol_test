"""Conservative HTTP client with pacing, bounded retries and safe errors."""
from __future__ import annotations
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone


class JsonHttpClient:
    def __init__(self, token: str = "", min_interval_seconds: float = 1.0, timeout: int = 20, retries: int = 4):
        self.token = token
        self.min_interval = max(0.0, min_interval_seconds)
        self.timeout = timeout
        self.retries = max(0, retries)
        self._last_request = 0.0

    def get(self, url: str, params: dict | None = None, extra_headers: dict | None = None):
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        return self._request("GET", url, None, extra_headers)

    def post(self, url: str, payload: dict | list, extra_headers: dict | None = None):
        return self._request("POST", url, payload, extra_headers)

    def patch(self, url: str, payload: dict, extra_headers: dict | None = None):
        return self._request("PATCH", url, payload, extra_headers)

    def _request(self, method: str, url: str, payload, extra_headers: dict | None = None):
        headers = {"Accept": "application/json", "User-Agent": "sol-market-monitor/0.2"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if extra_headers:
            headers.update(extra_headers)
        body = None if payload is None else json.dumps(payload, separators=(",", ":")).encode()
        if body is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(self.retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            req = urllib.request.Request(url, data=body, headers=headers, method=method)
            self._last_request = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as response:
                    raw = response.read()
                    return json.loads(raw.decode("utf-8")) if raw else None
            except urllib.error.HTTPError as exc:
                raw_error = exc.read(1200)
                detail = ""
                if raw_error:
                    try:
                        parsed_error = json.loads(raw_error.decode("utf-8", errors="replace"))
                        if isinstance(parsed_error, dict):
                            detail = str(parsed_error.get("message") or parsed_error.get("error") or "")
                    except Exception:
                        detail = raw_error.decode("utf-8", errors="replace").strip()
                quota_exhausted = exc.code == 429 and any(x in detail.lower() for x in ("daily_limit_reached", "traderspy_quota_exhausted", "quota_exhausted"))
                if quota_exhausted or exc.code not in (429, 500, 502, 503, 504) or attempt >= self.retries:
                    suffix = f": {detail[:600]}" if detail else ""
                    raise RuntimeError(f"HTTP {exc.code} from {urllib.parse.urlsplit(url).netloc}{suffix}") from None
                delay = self._retry_delay(exc.headers.get("Retry-After"), attempt)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                if attempt >= self.retries:
                    reason = getattr(exc, "reason", None)
                    detail = str(reason if reason is not None else exc)[:300]
                    raise RuntimeError(f"HTTP request failed: {type(exc).__name__}: {detail}") from None
                delay = min(30.0, 2.0 ** attempt)
            time.sleep(delay)
        raise RuntimeError("HTTP retry budget exhausted")

    @staticmethod
    def _retry_delay(value: str | None, attempt: int) -> float:
        if value:
            try:
                return max(1.0, min(60.0, float(value)))
            except ValueError:
                try:
                    dt = parsedate_to_datetime(value)
                    return max(1.0, min(60.0, (dt - datetime.now(timezone.utc)).total_seconds()))
                except Exception:
                    pass
        return min(30.0, 2.0 ** attempt)
