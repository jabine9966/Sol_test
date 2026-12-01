"""Local data storage and cleanup helpers.
Market downloads and intermediate snapshots are temporary. Signal records are
separate durable local state and are never removed by temporary-file cleanup.
"""
from __future__ import annotations
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any
from .config import TEMP_DATA_DIR, SIGNAL_STATE_DIR, COLLECTOR

GUARD_FILES = {"request_guard.lock", "request_guard_state.json"}


def ensure_dirs() -> None:
    TEMP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    SIGNAL_STATE_DIR.mkdir(parents=True, exist_ok=True)


def write_json_atomic(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def read_json(path: Path, default: Any = None) -> Any:
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return default


def cache_path(dataset_key: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in dataset_key)
    return TEMP_DATA_DIR / f"{safe}.json"


def read_cache(dataset_key: str, max_age_seconds: int | None = None) -> Any | None:
    path = cache_path(dataset_key)
    payload = read_json(path)
    if not isinstance(payload, dict) or "saved_at" not in payload or "data" not in payload:
        return None
    ttl = COLLECTOR.cache_ttl_seconds if max_age_seconds is None else max_age_seconds
    if time.time() - float(payload["saved_at"]) > ttl:
        return None
    return payload["data"]


def write_cache(dataset_key: str, data: Any) -> None:
    write_json_atomic(cache_path(dataset_key), {"saved_at": time.time(), "data": data})


def cleanup_temp_files(ttl_hours: int | None = None) -> dict[str, int]:
    """Remove only aged files in the temporary directory.

    Persistent request-guard files are never removed, even when stale, because
    unlinking an active lock path can break cross-process exclusion. Signal state
    is outside this folder and cannot be touched by this cleanup operation.
    """
    ensure_dirs()
    ttl = (COLLECTOR.temp_file_ttl_hours if ttl_hours is None else ttl_hours) * 3600
    now = time.time()
    removed_expired = removed_partial = 0
    for p in TEMP_DATA_DIR.iterdir():
        if not p.is_file() or p.name in GUARD_FILES:
            continue
        age = now - p.stat().st_mtime
        if p.suffix == ".tmp" and age > 300:
            p.unlink(missing_ok=True)
            removed_partial += 1
        elif age > ttl:
            p.unlink(missing_ok=True)
            removed_expired += 1
    return {"expired_removed": removed_expired, "partial_removed": removed_partial}
