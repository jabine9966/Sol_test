"""Persistent, cross-process request pacing and circuit breaker.

This conservative guard is shared by processes through a lock and JSON state file.
Only the collector should call it. Guard files are local runtime files and ignored
by Git. It is not a replacement for checking official OKX limits.
"""
from __future__ import annotations
import json
import os
import time
from pathlib import Path
from contextlib import contextmanager
from typing import Iterator
from .config import TEMP_DATA_DIR
from .storage import ensure_dirs, write_json_atomic

LOCK_PATH = TEMP_DATA_DIR / "request_guard.lock"
STATE_PATH = TEMP_DATA_DIR / "request_guard_state.json"

@contextmanager
def _file_lock() -> Iterator[None]:
    ensure_dirs()
    with LOCK_PATH.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

def _read_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"last_global": 0.0, "bucket_last": {}, "circuit_until": 0.0}

def wait_and_reserve(bucket: str, global_interval: float, bucket_interval: float) -> None:
    """Reserve the next request slot under a persistent process-shared lock."""
    with _file_lock():
        state = _read_state()
        now = time.time()
        circuit_until = float(state.get("circuit_until", 0.0))
        if now < circuit_until:
            raise RuntimeError(f"Collector circuit breaker cooldown active for {circuit_until-now:.1f}s")
        last_global = float(state.get("last_global", 0.0))
        last_bucket = float(state.get("bucket_last", {}).get(bucket, 0.0))
        wait = max(global_interval - (now - last_global), bucket_interval - (now - last_bucket), 0.0)
        if wait:
            time.sleep(wait)
        reserved = time.time()
        state.setdefault("bucket_last", {})[bucket] = reserved
        state["last_global"] = reserved
        write_json_atomic(STATE_PATH, state)

def open_circuit(cooldown_seconds: float) -> None:
    with _file_lock():
        state = _read_state()
        state["circuit_until"] = max(float(state.get("circuit_until", 0.0)), time.time() + cooldown_seconds)
        write_json_atomic(STATE_PATH, state)
