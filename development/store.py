"""Local project catalog and durable development activity."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4


@dataclass(frozen=True, slots=True)
class ProjectRecord:
    id: str
    name: str
    path: Path
    is_genie: bool


@dataclass(frozen=True, slots=True)
class DevelopmentEvent:
    id: str
    session_id: str
    project_id: str
    kind: str
    summary: str
    details: dict[str, object]
    created_at: datetime


@dataclass(frozen=True, slots=True)
class DevelopmentWork:
    id: str
    session_id: str
    project_id: str
    request: str
    route: str
    status: str
    result_summary: str
    updated_at: datetime


class DevelopmentStore:
    """Additive tables shared with Genie's existing SQLite database."""

    def __init__(self, database_path: Path, genie_root: Path, *, allowed_roots: tuple[Path, ...] | None = None) -> None:
        self.database_path = database_path
        self.genie_root = genie_root.resolve()
        self.allowed_roots = {path.resolve() for path in allowed_roots} if allowed_roots is not None else None
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._bootstrap()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def _bootstrap(self) -> None:
        with closing(self._connect()) as connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS development_projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    path TEXT NOT NULL UNIQUE,
                    is_genie INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS development_events (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_development_events_session "
                "ON development_events(session_id, created_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_development_events_project "
                "ON development_events(project_id, created_at)"
            )
            connection.execute("""
                CREATE TABLE IF NOT EXISTS development_work (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    request TEXT NOT NULL,
                    route TEXT NOT NULL,
                    status TEXT NOT NULL,
                    result_summary TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
            """)
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_development_work_project "
                "ON development_work(project_id, updated_at)"
            )
            connection.execute(
                "INSERT INTO development_projects(id, name, path, is_genie, created_at) "
                "VALUES(?, ?, ?, 1, ?) ON CONFLICT(id) DO UPDATE SET path=excluded.path",
                ("genie", "Genie", str(self.genie_root), datetime.now(timezone.utc).isoformat()),
            )
            connection.commit()

    def add_project(self, path: Path, name: str | None = None) -> ProjectRecord:
        resolved = path.expanduser().resolve()
        if self.allowed_roots is not None and resolved not in self.allowed_roots:
            raise ValueError("Nandi works only with its own development and KamaSutra.")
        if not resolved.is_dir():
            raise ValueError(f"Project directory does not exist: {resolved}")
        if resolved == self.genie_root:
            return self.get_project("genie")
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM development_projects WHERE path = ?", (str(resolved),)
            ).fetchone()
            if row is None:
                project_id = str(uuid4())
                connection.execute(
                    "INSERT INTO development_projects VALUES (?, ?, ?, 0, ?)",
                    (project_id, (name or resolved.name).strip() or resolved.name,
                     str(resolved), datetime.now(timezone.utc).isoformat()),
                )
                connection.commit()
                row = connection.execute(
                    "SELECT * FROM development_projects WHERE id = ?", (project_id,)
                ).fetchone()
        return self._project(row)

    def get_project(self, project_id: str) -> ProjectRecord | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM development_projects WHERE id = ?", (project_id,)
            ).fetchone()
        return self._project(row) if row is not None else None

    def remove_project(self, project_id: str) -> bool:
        """Unregister a project while preserving its conversations and files."""
        if project_id == "genie":
            return False
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                "DELETE FROM development_projects WHERE id = ? AND is_genie = 0",
                (project_id,),
            )
            connection.commit()
        return cursor.rowcount > 0

    def list_projects(self) -> tuple[ProjectRecord, ...]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM development_projects ORDER BY is_genie DESC, name COLLATE NOCASE"
            ).fetchall()
        return tuple(self._project(row) for row in rows)

    def add_event(
        self, session_id: str, project_id: str, kind: str, summary: str,
        details: dict[str, object] | None = None,
    ) -> DevelopmentEvent:
        event = DevelopmentEvent(
            id=str(uuid4()), session_id=session_id, project_id=project_id,
            kind=kind, summary=summary, details=details or {},
            created_at=datetime.now(timezone.utc),
        )
        with closing(self._connect()) as connection:
            connection.execute(
                "INSERT INTO development_events VALUES (?, ?, ?, ?, ?, ?, ?)",
                (event.id, session_id, project_id, kind, summary,
                 json.dumps(event.details, ensure_ascii=True), event.created_at.isoformat()),
            )
            connection.commit()
        return event

    def start_work(self, session_id: str, project_id: str, request: str, route: str) -> DevelopmentWork:
        work = DevelopmentWork(
            id=str(uuid4()), session_id=session_id, project_id=project_id,
            request=request, route=route, status="running", result_summary="",
            updated_at=datetime.now(timezone.utc),
        )
        with closing(self._connect()) as connection:
            connection.execute(
                "INSERT INTO development_work VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (work.id, work.session_id, work.project_id, work.request, work.route,
                 work.status, work.result_summary, work.updated_at.isoformat()),
            )
            connection.commit()
        return work

    def finish_work(self, work_id: str, *, success: bool, summary: str, cancelled: bool = False) -> None:
        with closing(self._connect()) as connection:
            connection.execute(
                "UPDATE development_work SET status = ?, result_summary = ?, updated_at = ? "
                "WHERE id = ? AND status = 'running'",
                ("cancelled" if cancelled else "completed" if success else "failed", summary[:1000],
                 datetime.now(timezone.utc).isoformat(), work_id),
            )
            connection.commit()

    def latest_work(self, project_id: str) -> DevelopmentWork | None:
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT * FROM development_work WHERE project_id = ? "
                "ORDER BY updated_at DESC, rowid DESC LIMIT 1", (project_id,),
            ).fetchone()
        if row is None:
            return None
        return DevelopmentWork(
            id=row["id"], session_id=row["session_id"], project_id=row["project_id"],
            request=row["request"], route=row["route"], status=row["status"],
            result_summary=row["result_summary"],
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def recent_events(self, session_id: str, limit: int = 200) -> tuple[DevelopmentEvent, ...]:
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT * FROM development_events WHERE session_id = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?", (session_id, limit),
            ).fetchall()
        return tuple(
            DevelopmentEvent(
                id=row["id"], session_id=row["session_id"], project_id=row["project_id"],
                kind=row["kind"], summary=row["summary"],
                details=json.loads(row["details_json"]),
                created_at=datetime.fromisoformat(row["created_at"]),
            )
            for row in reversed(rows)
        )

    def relevant_turns(
        self, project_id: str, query: str, *, exclude_session_id: str,
        limit: int = 4,
    ) -> tuple[str, ...]:
        """Recall short, matching turns from earlier chats for this project."""
        terms = {term for term in re.findall(r"[\w\u0980-\u09ff]+", query.lower()) if len(term) >= 4}
        if not terms:
            return ()
        try:
            with closing(self._connect()) as connection:
                sessions = connection.execute(
                    "SELECT id, metadata_json FROM conversation_sessions "
                    "ORDER BY started_at DESC LIMIT 200"
                ).fetchall()
                session_ids = []
                for session in sessions:
                    metadata = json.loads(session["metadata_json"])
                    if (session["id"] != exclude_session_id
                            and metadata.get("conversation_mode") == "development"
                            and metadata.get("project_id", "genie") == project_id):
                        session_ids.append(session["id"])
                if not session_ids:
                    return ()
                placeholders = ",".join("?" for _ in session_ids)
                rows = connection.execute(
                    f"SELECT speaker, text FROM conversation_turns WHERE session_id IN ({placeholders}) "
                    "ORDER BY created_at DESC LIMIT 400", session_ids,
                ).fetchall()
        except sqlite3.OperationalError:
            return ()
        ranked = []
        for row in rows:
            content = row["text"][:600]
            score = sum(term in content.lower() for term in terms)
            if score and row["speaker"] in {"user", "assistant"}:
                ranked.append((score, f"{row['speaker']}: {content}"))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return tuple(content for _, content in ranked[:limit])

    def recent_conversations(
        self, project_id: str, *, exclude_session_id: str, limit: int = 5,
    ) -> tuple[tuple[str, str], ...]:
        """List earlier Development chats for one project, newest first."""
        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT id, title, started_at, metadata_json FROM conversation_sessions "
                "ORDER BY started_at DESC LIMIT 500"
            ).fetchall()
        matches = []
        for row in rows:
            metadata = json.loads(row["metadata_json"])
            if (row["id"] != exclude_session_id
                    and metadata.get("conversation_mode") == "development"
                    and metadata.get("project_id", "genie") == project_id):
                when = datetime.fromisoformat(row["started_at"]).astimezone().strftime("%b %d, %H:%M")
                matches.append((row["title"], when))
                if len(matches) >= limit:
                    break
        return tuple(matches)

    @staticmethod
    def _project(row: sqlite3.Row) -> ProjectRecord:
        return ProjectRecord(
            id=row["id"], name=row["name"], path=Path(row["path"]),
            is_genie=bool(row["is_genie"]),
        )
