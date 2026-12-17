"""Read and normalize the QwenPaw Binance snapshot contract."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

TIMEFRAMES = ("5m", "15m", "30m", "1h", "2h", "4h")
WINDOWS = {"5m": 1, "15m": 3, "30m": 6, "1h": 12, "2h": 24, "4h": 48, "8h": 96}
GLOBAL_ACCOUNT_WINDOWS = {"15m": 1, "30m": 2, "1h": 4, "2h": 8, "4h": 16, "8h": 32}
FIVE_MINUTES_MS = 5 * 60 * 1000
FIFTEEN_MINUTES_MS = 15 * 60 * 1000
FILES = (
    "klines.json", "open_interest.json", "taker_flow.json",
    "top_trader_accounts.json", "top_trader_positions.json",
    "global_account_ratio.json", "orderbook.json", "mark_premium_funding.json",
)


def _iso_ms(value: int) -> str:
    return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc).isoformat()


def _read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read snapshot {path.name}: {type(exc).__name__}") from None
    if not isinstance(value, dict):
        raise ValueError(f"snapshot {path.name} must be a JSON object")
    if value.get("symbol") != "SOLUSDT":
        raise ValueError(f"snapshot {path.name} has an unexpected symbol")
    if value.get("schema_version") != 1:
        raise ValueError(f"snapshot {path.name} has an unsupported schema_version")
    if not isinstance(value.get("collected_at"), str):
        raise ValueError(f"snapshot {path.name} is missing collected_at")
    return value


def load_bundle(snapshot_dir: str | Path) -> dict[str, Any]:
    root = Path(snapshot_dir)
    manifest_path = root / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read manifest.json: {type(exc).__name__}") from None
    if manifest.get("status") != "completed" or manifest.get("symbol") != "SOLUSDT":
        raise ValueError("QwenPaw manifest is not a completed SOLUSDT snapshot")
    datasets = manifest.get("datasets", {})
    required = {
        "klines", "open_interest", "taker_flow", "top_trader_accounts",
        "top_trader_positions", "global_account_ratio", "orderbook", "mark_premium_funding",
    }
    missing = sorted(required - set(datasets))
    if missing:
        raise ValueError("manifest is missing datasets: " + ", ".join(missing))
    failed = [name for name in required if datasets[name].get("status") != "ok"]
    if failed:
        raise ValueError("manifest datasets are not healthy: " + ", ".join(sorted(failed)))
    files = {name: _read(root / name) for name in FILES if (root / name).is_file()}
    for name in required:
        if name + ".json" not in files:
            raise ValueError(f"manifest dataset {name} is missing its snapshot file")
    if datasets.get("global_account_ratio", {}).get("status") == "ok" and "global_account_ratio.json" not in files:
        raise ValueError("manifest global_account_ratio dataset is missing its snapshot file")
    collected = datetime.fromisoformat(manifest["collected_at"].replace("Z", "+00:00"))
    if collected.tzinfo is None:
        raise ValueError("manifest collected_at must include a timezone")
    return {"manifest": manifest, "files": files, "snapshot_dir": str(root)}


def _series(bundle: dict, name: str, period: str | None = None) -> list[dict]:
    data = bundle["files"][name]["data"]
    if not isinstance(data, list) or not data:
        raise ValueError(f"{name} has no historical records")
    if period is not None:
        data = [row for row in data if row.get("period") == period]
        if not data:
            raise ValueError(f"{name} has no {period} historical records")
    return sorted(data, key=lambda row: int(row["timestamp"]))


def _window_pair(rows: list[dict], filename: str, interval: str, bars: int, step_ms: int) -> tuple[dict, dict]:
    required = bars + 1
    if len(rows) < required:
        raise ValueError(
            f"{filename} {interval} window requires {required} records at "
            f"{step_ms // 60000}-minute cadence; found {len(rows)}"
        )
    window = rows[-required:]
    timestamps = [int(row["timestamp"]) for row in window]
    for previous, current in zip(timestamps, timestamps[1:]):
        if current - previous != step_ms:
            raise ValueError(
                f"{filename} {interval} window has a timestamp gap or duplicate; "
                f"expected {step_ms} ms cadence"
            )
    return window[-1], window[0]


def build_market_payload(bundle: dict, symbol: str = "SOLUSDT") -> dict:
    manifest = bundle["manifest"]
    files = bundle["files"]
    as_of = datetime.fromisoformat(manifest["collected_at"].replace("Z", "+00:00"))
    as_of_ms = int(as_of.timestamp() * 1000)

    candle_file = files["klines.json"]["data"]
    candles: dict[str, list[dict]] = {}
    for timeframe in TIMEFRAMES:
        raw = candle_file.get(timeframe, [])
        if not isinstance(raw, list):
            raise ValueError(f"klines.{timeframe} must be an array")
        closed = [x for x in raw if int(x["close_time_ms"]) <= as_of_ms]
        if not closed:
            raise ValueError(f"no fully closed {timeframe} candles in QwenPaw snapshot")
        candles[timeframe] = [{
            "source": "binance", "exchange": "binance", "symbol": symbol,
            "open_time": _iso_ms(row["open_time_ms"]),
            "close_time": _iso_ms(row["close_time_ms"]),
            "open": row["open"], "high": row["high"], "low": row["low"], "close": row["close"],
            "volume": row.get("volume"), "quote_volume": row.get("quote_volume"),
            "trade_count": row.get("trade_count"),
        } for row in closed]

    oi_data = files["open_interest.json"]["data"]
    oi_history = sorted(oi_data.get("history_5m", []), key=lambda x: int(x["timestamp"]))
    if len(oi_history) < 97:
        raise ValueError("open_interest history must contain at least 97 five-minute records")
    oi_rows = []
    for interval, bars in WINDOWS.items():
        current = oi_history[-1]
        baseline = oi_history[-(bars + 1)]
        current_contracts = float(current["sumOpenInterest"])
        current_usd = float(current["sumOpenInterestValue"])
        base_contracts = float(baseline["sumOpenInterest"])
        base_usd = float(baseline["sumOpenInterestValue"])
        change = current_contracts - base_contracts
        change_usd = current_usd - base_usd
        oi_rows.append({
            "source": "binance", "exchange": "binance", "symbol": symbol, "interval": interval,
            "oi_contracts": current_contracts, "oi_usd": current_usd,
            "oi_change": change,
            "oi_change_pct": (change / base_contracts * 100.0) if base_contracts else None,
            "oi_change_usd": change_usd,
            "oi_change_usd_pct": (change_usd / base_usd * 100.0) if base_usd else None,
            "captured_at": _iso_ms(current["timestamp"]),
            "metadata": {"baseline_at": _iso_ms(baseline["timestamp"]), "baseline_oi_contracts": base_contracts, "baseline_oi_usd": base_usd},
        })

    taker_rows = _series(bundle, "taker_flow.json")
    if len(taker_rows) < 96:
        raise ValueError("taker_flow history must contain at least 96 five-minute records")
    flow = []
    for interval, bars in WINDOWS.items():
        window = taker_rows[-bars:]
        buy = sum(float(x["buyVol"]) for x in window)
        sell = sum(float(x["sellVol"]) for x in window)
        flow.append({
            "source": "binance", "exchange": "binance", "symbol": symbol, "interval": interval,
            "taker_buy_volume": buy, "taker_sell_volume": sell, "volume_delta": buy - sell,
            "cvd_value": buy - sell, "cvd_baseline": _iso_ms(window[0]["timestamp"]),
            "captured_at": _iso_ms(window[-1]["timestamp"]),
            "metadata": {"bars": bars, "buy_sell_ratio": (buy / sell) if sell else None},
        })

    structures = []
    for filename, structure_type in (
        ("top_trader_accounts.json", "account_ratio"),
        ("top_trader_positions.json", "position_ratio"),
    ):
        rows = _series(bundle, filename)
        for interval, bars in WINDOWS.items():
            current, baseline = _window_pair(rows, filename, interval, bars, FIVE_MINUTES_MS)
            long_ratio = float(current["longAccount"])
            short_ratio = float(current["shortAccount"])
            structures.append({
                "source": "binance", "exchange": "binance", "symbol": symbol,
                "structure_type": structure_type, "trader_group": "top_trader",
                "long_ratio": long_ratio, "short_ratio": short_ratio,
                "long_short_ratio": float(current["longShortRatio"]), "interval": interval,
                "captured_at": _iso_ms(current["timestamp"]),
                "metadata": {
                    "baseline_at": _iso_ms(baseline["timestamp"]),
                    "baseline_long_ratio": float(baseline["longAccount"]),
                    "baseline_short_ratio": float(baseline["shortAccount"]),
                    "baseline_long_short_ratio": float(baseline["longShortRatio"]),
                    "long_ratio_change": long_ratio - float(baseline["longAccount"]),
                    "short_ratio_change": short_ratio - float(baseline["shortAccount"]),
                    "long_short_ratio_change": float(current["longShortRatio"]) - float(baseline["longShortRatio"]),
                },
            })

    if "global_account_ratio.json" in files:
        # Binance globalLongShortAccountRatio does not support an 8h period.
        # Use only its 15m series and derive all requested windows from 15m bars.
        rows = _series(bundle, "global_account_ratio.json", period="15m")
        for interval, bars in GLOBAL_ACCOUNT_WINDOWS.items():
            current, baseline = _window_pair(
                rows, "global_account_ratio.json", interval, bars, FIFTEEN_MINUTES_MS
            )
            long_ratio = float(current["longAccount"])
            short_ratio = float(current["shortAccount"])
            long_short_ratio = float(current["longShortRatio"])
            structures.append({
                "source": "binance", "exchange": "binance", "symbol": symbol,
                "structure_type": "account_ratio", "trader_group": "all_accounts",
                "long_ratio": long_ratio, "short_ratio": short_ratio,
                "long_short_ratio": long_short_ratio, "interval": interval,
                "captured_at": _iso_ms(current["timestamp"]),
                "metadata": {
                    "baseline_at": _iso_ms(baseline["timestamp"]),
                    "baseline_long_ratio": float(baseline["longAccount"]),
                    "baseline_short_ratio": float(baseline["shortAccount"]),
                    "baseline_long_short_ratio": float(baseline["longShortRatio"]),
                    "long_ratio_change": long_ratio - float(baseline["longAccount"]),
                    "short_ratio_change": short_ratio - float(baseline["shortAccount"]),
                    "long_short_ratio_change": long_short_ratio - float(baseline["longShortRatio"]),
                },
            })

    premium = files["mark_premium_funding.json"]["data"]["premium_index"]
    funding_time = int(premium.get("time") or as_of_ms)
    funding = [{
        "source": "binance", "exchange": "binance", "symbol": symbol,
        "funding_rate": float(premium["lastFundingRate"]),
        "next_funding_time": _iso_ms(premium["nextFundingTime"]) if premium.get("nextFundingTime") else None,
        "interval": "funding_event", "captured_at": _iso_ms(funding_time),
        "metadata": {
            "mark_price": premium.get("markPrice"), "index_price": premium.get("indexPrice"),
            "interest_rate": premium.get("interestRate"),
        },
    }]
    return {
        "as_of": as_of.isoformat(),
        "candles": candles,
        "open_interest": oi_rows,
        "taker_flow": flow,
        "market_structure": structures,
        "funding": funding,
        "liquidations": [],
        "source_status": {"binance": {"status": "ok", "provider": "QwenPaw", "updated_at": as_of.isoformat()}},
    }


class QwenPawSnapshotProvider:
    def __init__(self, snapshot_dir: str | Path):
        self.snapshot_dir = Path(snapshot_dir)

    def bundle(self) -> dict:
        return load_bundle(self.snapshot_dir)

    def snapshot(self, symbol: str = "SOLUSDT") -> dict:
        return build_market_payload(self.bundle(), symbol)
