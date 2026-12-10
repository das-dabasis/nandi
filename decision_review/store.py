"""Separate bounded SQLite record of model opinions."""
from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
import sqlite3
import threading


class ReviewStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS reviews (
                review_id TEXT PRIMARY KEY, moment_id TEXT NOT NULL, snapshot_hash TEXT NOT NULL,
                snapshot_json TEXT NOT NULL, created_ms INTEGER NOT NULL, status TEXT NOT NULL,
                review_json TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS review_moment ON reviews(moment_id,created_ms DESC)")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=2)

    def save(self, record: dict) -> None:
        with self._lock, closing(self._connect()) as db, db:
            db.execute("INSERT OR REPLACE INTO reviews VALUES (?,?,?,?,?,?,?)",
                       (record["review_id"], record["moment_id"], record["snapshot_hash"],
                        json.dumps(record["snapshot"], allow_nan=False), record["created_ms"],
                        record["status"], json.dumps(record, allow_nan=False)))
            db.execute("""DELETE FROM reviews WHERE review_id IN
                (SELECT review_id FROM reviews ORDER BY created_ms DESC LIMIT -1 OFFSET 1000)""")

    def for_moment(self, moment_id: str) -> list[dict]:
        with self._lock, closing(self._connect()) as db:
            rows = db.execute("SELECT review_json FROM reviews WHERE moment_id=? ORDER BY created_ms DESC LIMIT 30",
                              (moment_id,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def get_for_moment(self, moment_id: str, review_id: str) -> dict | None:
        with self._lock, closing(self._connect()) as db:
            row = db.execute("SELECT review_json FROM reviews WHERE moment_id=? AND review_id=?",
                             (moment_id, review_id)).fetchone()
        return json.loads(row[0]) if row else None
