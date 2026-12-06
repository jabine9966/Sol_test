from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    note TEXT
);
CREATE TABLE IF NOT EXISTS raw_records (
    record_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    data_type TEXT NOT NULL,
    symbol TEXT,
    event_time_ms INTEGER,
    collected_at TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    source_endpoint TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_raw_type_symbol_time
    ON raw_records(data_type, symbol, event_time_ms);
CREATE TABLE IF NOT EXISTS orderbook_snapshots (
    snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    exchange_time_ms INTEGER,
    captured_at TEXT NOT NULL,
    last_update_id INTEGER,
    bids_json TEXT NOT NULL,
    asks_json TEXT NOT NULL,
    is_complete INTEGER NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(run_id)
);
CREATE INDEX IF NOT EXISTS idx_book_symbol_time
    ON orderbook_snapshots(symbol, exchange_time_ms);
CREATE TABLE IF NOT EXISTS data_gaps (
    gap_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    data_type TEXT NOT NULL,
    symbol TEXT,
    start_time_ms INTEGER,
    end_time_ms INTEGER,
    reason TEXT NOT NULL,
    FOREIGN KEY(run_id) REFERENCES runs(run_id)
);
"""


class Store:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    @staticmethod
    def now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def start_run(self) -> int:
        cur = self.conn.execute(
            "INSERT INTO runs(started_at,status) VALUES(?,?)", (self.now(), "RUNNING")
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def finish_run(self, run_id: int, status: str, note: str = "") -> None:
        self.conn.execute(
            "UPDATE runs SET finished_at=?,status=?,note=? WHERE run_id=?",
            (self.now(), status, note, run_id),
        )
        self.conn.commit()

    def latest_finished_run(self) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM runs WHERE status IN ('SUCCESS','PARTIAL') ORDER BY run_id DESC LIMIT 1"
        ).fetchone()

    def save_raw(
        self, run_id: int, data_type: str, payload: Any, endpoint: str,
        symbol: str | None = None, event_time_ms: int | None = None,
    ) -> None:
        self.conn.execute(
            """INSERT INTO raw_records
            (run_id,data_type,symbol,event_time_ms,collected_at,payload_json,source_endpoint)
            VALUES(?,?,?,?,?,?,?)""",
            (run_id, data_type, symbol, event_time_ms, self.now(),
             json.dumps(payload, separators=(",", ":"), ensure_ascii=False), endpoint),
        )
        self.conn.commit()

    def save_book(self, run_id: int, symbol: str, book: dict[str, Any]) -> None:
        bids, asks = book.get("bids"), book.get("asks")
        complete = bool(bids) and bool(asks)
        self.conn.execute(
            """INSERT INTO orderbook_snapshots
            (run_id,symbol,exchange_time_ms,captured_at,last_update_id,bids_json,asks_json,is_complete)
            VALUES(?,?,?,?,?,?,?,?)""",
            (run_id, symbol, book.get("T"), self.now(), book.get("lastUpdateId"),
             json.dumps(bids or []), json.dumps(asks or []), int(complete)),
        )
        self.conn.commit()

    def save_gap(
        self, run_id: int, data_type: str, reason: str,
        symbol: str | None = None, start_ms: int | None = None, end_ms: int | None = None,
    ) -> None:
        self.conn.execute(
            """INSERT INTO data_gaps
            (run_id,data_type,symbol,start_time_ms,end_time_ms,reason)
            VALUES(?,?,?,?,?,?)""",
            (run_id, data_type, symbol, start_ms, end_ms, reason),
        )
        self.conn.commit()

    def latest_run_started_ms(self) -> int | None:
        row = self.conn.execute(
            "SELECT started_at FROM runs WHERE status IN ('SUCCESS','PARTIAL') ORDER BY run_id DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        dt = datetime.fromisoformat(row["started_at"])
        return int(dt.timestamp() * 1000)

    def count(self, table: str) -> int:
        if table not in {"raw_records", "orderbook_snapshots", "data_gaps", "runs"}:
            raise ValueError("Unsupported table")
        return int(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
