"""Additive SQLite tables for Git backup policies and recoverable operations."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from uuid import uuid4


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


class GitBackupStore:
    def __init__(self, database_path: Path) -> None:
        self.database_path = database_path
        with closing(self.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS git_backup_policies (
                    id TEXT PRIMARY KEY, root TEXT NOT NULL, branch TEXT NOT NULL,
                    remote TEXT NOT NULL, remote_url TEXT NOT NULL, enabled INTEGER NOT NULL,
                    authorized_at TEXT NOT NULL, last_nightly TEXT NOT NULL DEFAULT '',
                    pending_day TEXT NOT NULL DEFAULT '', last_attempt REAL NOT NULL DEFAULT 0,
                    last_local TEXT NOT NULL DEFAULT '', last_remote TEXT NOT NULL DEFAULT '',
                    local_commit TEXT NOT NULL DEFAULT '', remote_commit TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT '', UNIQUE(root, branch));
                CREATE TABLE IF NOT EXISTS git_backup_operations (
                    id TEXT PRIMARY KEY, policy_id TEXT NOT NULL, started_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, phase TEXT NOT NULL, head_before TEXT NOT NULL DEFAULT '',
                    local_commit TEXT NOT NULL DEFAULT '', remote_commit TEXT NOT NULL DEFAULT '',
                    files_json TEXT NOT NULL DEFAULT '[]', message TEXT NOT NULL DEFAULT '');
                CREATE INDEX IF NOT EXISTS idx_git_backup_history
                    ON git_backup_operations(policy_id, started_at);
            """)

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.database_path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def authorize(self, root: Path, branch: str, remote: str, url: str) -> dict:
        with closing(self.connect()) as db:
            db.execute("""INSERT INTO git_backup_policies
                (id,root,branch,remote,remote_url,enabled,authorized_at,status) VALUES(?,?,?,?,?,1,?,?)
                ON CONFLICT(root,branch) DO UPDATE SET remote=excluded.remote,
                remote_url=excluded.remote_url,enabled=1,authorized_at=excluded.authorized_at,
                last_remote=CASE WHEN remote=excluded.remote AND remote_url=excluded.remote_url THEN last_remote ELSE '' END,
                remote_commit=CASE WHEN remote=excluded.remote AND remote_url=excluded.remote_url THEN remote_commit ELSE '' END,
                last_nightly=CASE WHEN remote=excluded.remote AND remote_url=excluded.remote_url THEN last_nightly ELSE '' END,
                status=excluded.status,pending_day='',last_attempt=0""",
                (str(uuid4()), str(root.resolve()), branch, remote, url, utc_timestamp(), "Nightly commit and push authorized"))
            db.commit()
            return dict(db.execute("SELECT * FROM git_backup_policies WHERE root=? AND branch=?",
                                   (str(root.resolve()), branch)).fetchone())

    def policies(self, *, enabled_only: bool = False) -> list[dict]:
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM git_backup_policies" +
                              (" WHERE enabled=1" if enabled_only else "") + " ORDER BY root,branch").fetchall()
            return [dict(row) for row in rows]

    def policy(self, policy_id: str) -> dict:
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM git_backup_policies WHERE id=?", (policy_id,)).fetchone()
            if row is None:
                raise ValueError("Git backup authorization was not found.")
            return dict(row)

    def update_policy(self, policy_id: str, **values: object) -> None:
        allowed = {"enabled", "status", "last_nightly", "pending_day", "last_attempt",
                   "last_local", "last_remote", "local_commit", "remote_commit"}
        if not values or not set(values) <= allowed:
            raise ValueError("Invalid Git policy update")
        with closing(self.connect()) as db:
            db.execute("UPDATE git_backup_policies SET " + ",".join(key + "=?" for key in values) + " WHERE id=?",
                       (*values.values(), policy_id))
            db.commit()

    def begin(self, policy_id: str) -> str:
        identifier = str(uuid4())
        stamp = utc_timestamp()
        with closing(self.connect()) as db:
            db.execute("INSERT INTO git_backup_operations(id,policy_id,started_at,updated_at,phase) VALUES(?,?,?,?,?)",
                       (identifier, policy_id, stamp, stamp, "inspecting"))
            db.commit()
        return identifier

    def progress(self, operation_id: str, phase: str, **values: object) -> None:
        if not set(values) <= {"head_before", "local_commit", "remote_commit", "files_json", "message"}:
            raise ValueError("Invalid Git operation update")
        fields = {"phase": phase, "updated_at": utc_timestamp(), **values}
        with closing(self.connect()) as db:
            db.execute("UPDATE git_backup_operations SET " + ",".join(key + "=?" for key in fields) + " WHERE id=?",
                       (*fields.values(), operation_id))
            db.commit()

    def history(self, policy_id: str, limit: int = 10) -> list[dict]:
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM git_backup_operations WHERE policy_id=? ORDER BY started_at DESC LIMIT ?",
                (policy_id, limit)).fetchall()]

    def unfinished(self) -> list[dict]:
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("""SELECT o.*, p.root, p.branch FROM git_backup_operations o
                JOIN git_backup_policies p ON p.id=o.policy_id
                WHERE phase IN ('inspecting','staging','committing','local_saved','pushing','verifying')""").fetchall()]
