#!/usr/bin/env python3
"""Standalone Binance USD-M SOLUSDT data collector; stdlib only."""
from __future__ import annotations
import json, os, sys, time, urllib.parse, urllib.request, urllib.error, tempfile, shutil
from pathlib import Path
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parent
REPO = Path(os.getenv("REPO_DIR", ROOT.parents[1])).expanduser().resolve()
SYMBOL = os.getenv("SYMBOL", "SOLUSDT").upper()
BASE = os.getenv("BASE_URL", "https://fapi.binance.com").rstrip("/")
TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "15"))
RETRIES = int(os.getenv("MAX_RETRIES", "3"))
HISTORY_DAYS = min(max(int(os.getenv("HISTORY_DAYS", "8")), 1), 8)
DEPTH_LIMIT = int(os.getenv("ORDERBOOK_LIMIT", "100"))
LATEST = REPO / "data/binance/latest"
HISTORY = ROOT / "var/history"
TIMEFRAMES = ["5m", "15m", "30m", "1h", "2h", "4h"]

def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

def request_json(path, params=None):
    query = urllib.parse.urlencode(params or {})
    url = BASE + path + (("?" + query) if query else "")
    headers = {"User-Agent": "SolTest-BinanceCollector/1.0", "Accept": "application/json"}
    last = None
    for attempt in range(RETRIES):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read(1000).decode("utf-8", "replace")
            last = RuntimeError(f"HTTP {exc.code} {path}: {body}")
            if exc.code not in (418, 429, 500, 502, 503, 504):
                raise last
            retry_after = exc.headers.get("Retry-After")
            delay = int(retry_after) if retry_after and retry_after.isdigit() else min(2 ** attempt, 20)
            time.sleep(delay)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last = exc
            time.sleep(min(2 ** attempt, 20))
    raise RuntimeError(f"request failed after retries: {last}")

def fetch_klines(interval):
    # 8 days, paginated; Binance max limit is 1500 per request.
    start = int((datetime.now(timezone.utc) - timedelta(days=HISTORY_DAYS)).timestamp() * 1000)
    end = int(datetime.now(timezone.utc).timestamp() * 1000)
    rows, cursor = [], start
    while cursor < end:
        batch = request_json("/fapi/v1/klines", {"symbol": SYMBOL, "interval": interval, "startTime": cursor, "endTime": end, "limit": 1500})
        if not batch: break
        rows.extend(batch)
        next_cursor = int(batch[-1][0]) + 1
        if next_cursor <= cursor: break
        cursor = next_cursor
        if len(batch) < 1500: break
        time.sleep(0.12)
    keys = ["open_time_ms","open","high","low","close","volume","close_time_ms","quote_volume","trade_count","taker_buy_base_volume","taker_buy_quote_volume","ignore"]
    out = []
    for row in rows:
        item = dict(zip(keys, row))
        for field in ("open_time_ms", "close_time_ms", "trade_count"):
            item[field] = int(item[field])
        for field in ("open", "high", "low", "close", "volume", "quote_volume", "taker_buy_base_volume", "taker_buy_quote_volume"):
            item[field] = float(item[field])
        out.append(item)
    return out

def collect():
    started = now_iso()
    errors, datasets = {}, {}
    def capture(name, fn):
        try:
            data = fn()
            if data is None or data == []:
                raise RuntimeError("empty response")
            datasets[name] = {"status":"ok","collected_at":now_iso(),"data":data}
        except Exception as exc:
            errors[name] = str(exc)[:1000]
            datasets[name] = {"status":"failed","collected_at":now_iso(),"error":str(exc)[:1000]}
    capture("klines", lambda: {tf: fetch_klines(tf) for tf in TIMEFRAMES})
    capture("open_interest", lambda: {
        "current": request_json("/fapi/v1/openInterest", {"symbol":SYMBOL}),
        "history_5m": request_json("/futures/data/openInterestHist", {"symbol":SYMBOL,"period":"5m","limit":500})
    })
    capture("taker_flow", lambda: request_json("/futures/data/takerlongshortRatio", {"symbol":SYMBOL,"period":"5m","limit":500}))
    capture("top_trader_accounts", lambda: request_json("/futures/data/topLongShortAccountRatio", {"symbol":SYMBOL,"period":"5m","limit":500}))
    capture("top_trader_positions", lambda: request_json("/futures/data/topLongShortPositionRatio", {"symbol":SYMBOL,"period":"5m","limit":500}))
    capture("global_account_ratio", lambda: request_json("/futures/data/globalLongShortAccountRatio", {"symbol":SYMBOL,"period":"5m","limit":500}))
    capture("orderbook", lambda: request_json("/fapi/v1/depth", {"symbol":SYMBOL,"limit":DEPTH_LIMIT}))
    capture("mark_premium_funding", lambda: {
        "premium_index": request_json("/fapi/v1/premiumIndex", {"symbol":SYMBOL}),
        "funding_history": request_json("/fapi/v1/fundingRate", {"symbol":SYMBOL,"limit":100})
    })

    # Persist successful observations to bounded local JSONL history.
    HISTORY.mkdir(parents=True, exist_ok=True)
    cutoff = datetime.now(timezone.utc) - timedelta(days=HISTORY_DAYS)
    for name, item in datasets.items():
        if item["status"] != "ok": continue
        # Rolling historical endpoints are already included in latest snapshots.
        # Append only point-in-time observations to avoid duplicating hundreds of rows every 5 minutes.
        if name == "open_interest":
            history_data = item["data"].get("current")
        elif name in ("orderbook", "mark_premium_funding"):
            history_data = item["data"]
        else:
            continue
        path = HISTORY / f"{name}.jsonl"
        record = {"collected_at":item["collected_at"],"symbol":SYMBOL,"data":history_data}
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, separators=(",",":"), ensure_ascii=False) + "\n")
        prune_jsonl(path, cutoff)

    # Publish latest snapshots atomically. Keep last good file if any dataset failed.
    LATEST.mkdir(parents=True, exist_ok=True)
    files = {}
    for name, item in datasets.items():
        if item["status"] != "ok": continue
        filename = f"{name}.json"
        atomic_json(LATEST / filename, {
            "schema_version":1,"symbol":SYMBOL,"source":"Binance USD-M Futures",
            "collected_at":item["collected_at"],"data":item["data"]
        })
        files[filename] = {"status":"ok","path":f"data/binance/latest/{filename}"}
    complete = not errors and len(files) == 8
    manifest = {
        "schema_version":1,"status":"completed" if complete else "partial",
        "symbol":SYMBOL,"started_at":started,"collected_at":now_iso(),
        "data_through":now_iso(),"timeframes":TIMEFRAMES,
        "history_retention_days":HISTORY_DAYS,"files":files,
        "datasets":{k:{"status":v["status"],"collected_at":v["collected_at"],"error":v.get("error")} for k,v in datasets.items()},
        "errors":errors
    }
    atomic_json(LATEST / "manifest.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0 if complete else 2

def atomic_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name+".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(obj,f,ensure_ascii=False,separators=(",",":"))
            f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def prune_jsonl(path, cutoff):
    tmp = path.with_suffix(".jsonl.tmp")
    with path.open("r",encoding="utf-8") as src, tmp.open("w",encoding="utf-8") as dst:
        for line in src:
            try:
                row=json.loads(line)
                stamp=datetime.fromisoformat(row["collected_at"].replace("Z","+00:00"))
                if stamp >= cutoff: dst.write(line)
            except Exception:
                continue
    os.replace(tmp,path)

if __name__ == "__main__":
    sys.exit(collect())
