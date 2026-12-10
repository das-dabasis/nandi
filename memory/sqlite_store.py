"""SQLite-backed storage for sessions, turns, memories, and routing events."""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Sequence

from .repository import AssistantRepository
from .schema import (
    ALLOWED_TASK_STATUSES,
    AssistantTaskDraft,
    AssistantTaskRecord,
    ConversationSessionDraft,
    ConversationSessionRecord,
    ConversationTurnDraft,
    ConversationTurnRecord,
    KnowledgeMemoryDraft,
    KnowledgeMemoryRecord,
    ResponseEventDraft,
    ResponseEventRecord,
    ToolEventDraft,
    ToolEventRecord,
    utc_now,
)


@dataclass(frozen=True, slots=True)
class SQLiteAssistantStoreConfig:
    """Configuration for the assistant SQLite store."""

    database_path: Path


def build_sqlite_schema() -> tuple[str, ...]:
    """Return schema statements for all assistant tables."""
    return (
        """
CREATE TABLE IF NOT EXISTS conversation_sessions (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    title TEXT NOT NULL,
    metadata_json TEXT NOT NULL
);
""".strip(),
        """
CREATE TABLE IF NOT EXISTS conversation_turns (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    speaker TEXT NOT NULL,
    text TEXT NOT NULL,
    language TEXT NOT NULL,
    turn_index INTEGER NOT NULL,
    source_type TEXT NOT NULL,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL
);
""".strip(),
        """
CREATE TABLE IF NOT EXISTS knowledge_memory (
    id TEXT PRIMARY KEY,
    memory_type TEXT NOT NULL,
    domain TEXT NOT NULL,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    summary TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    source_type TEXT NOT NULL,
    source_ref TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    importance_score REAL NOT NULL
);
""".strip(),
        """
CREATE TABLE IF NOT EXISTS response_events (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    user_turn_id TEXT NOT NULL,
    assistant_turn_id TEXT NOT NULL,
    response_source TEXT NOT NULL,
    memory_hit_count INTEGER NOT NULL,
    local_model_used TEXT,
    cloud_model_used TEXT,
    tool_used TEXT,
    confidence_score REAL NOT NULL,
    created_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL
);
""".strip(),
        """
CREATE TABLE IF NOT EXISTS tool_events (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    turn_id TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    input_payload_json TEXT NOT NULL,
    output_payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
""".strip(),
        """
CREATE TABLE IF NOT EXISTS assistant_tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    instructions_text TEXT NOT NULL,
    preferred_language TEXT NOT NULL,
    task_type TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    cancelled_at TEXT,
    last_heartbeat_at TEXT,
    session_id TEXT,
    user_turn_id TEXT,
    assistant_turn_id TEXT,
    result_summary TEXT NOT NULL,
    error_message TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    archived_at TEXT
);
""".strip(),
        "CREATE INDEX IF NOT EXISTS idx_turns_session_id ON conversation_turns(session_id, turn_index);",
        "CREATE INDEX IF NOT EXISTS idx_turns_created_at ON conversation_turns(created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_sessions_started_at ON conversation_sessions(started_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_knowledge_updated_at ON knowledge_memory(updated_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_response_events_created_at ON response_events(created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_tool_events_created_at ON tool_events(created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_assistant_tasks_status_created_at ON assistant_tasks(status, created_at ASC);",
        "CREATE INDEX IF NOT EXISTS idx_assistant_tasks_updated_at ON assistant_tasks(updated_at DESC);",
    )


class SQLiteAssistantStore(AssistantRepository):
    """SQLite implementation for the standalone assistant."""

    def __init__(self, config: SQLiteAssistantStoreConfig) -> None:
        self.config = config
        self._bootstrap()

    def create_task(self, task_id: str, draft: AssistantTaskDraft, *, status: str = "pending") -> AssistantTaskRecord:
        if status not in {"draft", "pending"}:
            raise ValueError("New tasks must be draft or pending.")
        created_at = draft.created_at or utc_now()
        statement = """
INSERT INTO assistant_tasks (
    id, title, instructions_text, preferred_language, task_type, status, created_at, updated_at,
    started_at, completed_at, cancelled_at, last_heartbeat_at, session_id, user_turn_id,
    assistant_turn_id, result_summary, error_message, metadata_json
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(
                statement,
                (
                    task_id,
                    draft.title,
                    draft.instructions_text,
                    draft.preferred_language,
                    draft.task_type,
                    status,
                    created_at.isoformat(),
                    created_at.isoformat(),
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    "",
                    "",
                    json.dumps(draft.metadata, ensure_ascii=True),
                ),
            )
            connection.commit()
        return self.get_task(task_id)  # type: ignore[return-value]

    def update_draft_task(self, task_id: str, *, title: str, instructions_text: str) -> AssistantTaskRecord | None:
        if not title.strip() or not instructions_text.strip():
            raise ValueError("Task title and instructions must not be empty.")
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                "UPDATE assistant_tasks SET title = ?, instructions_text = ?, updated_at = ? "
                "WHERE id = ? AND status = 'draft' AND archived_at IS NULL;",
                (title.strip(), instructions_text.strip(), now, task_id),
            )
            connection.commit()
        return self.get_task(task_id) if cursor.rowcount else None

    def queue_draft_task(self, task_id: str) -> AssistantTaskRecord | None:
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                "UPDATE assistant_tasks SET status = 'pending', updated_at = ? "
                "WHERE id = ? AND status = 'draft' AND archived_at IS NULL;", (now, task_id),
            )
            connection.commit()
        return self.get_task(task_id) if cursor.rowcount else None

    def queue_all_draft_tasks(self) -> int:
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                "UPDATE assistant_tasks SET status = 'pending', updated_at = ? "
                "WHERE status = 'draft' AND archived_at IS NULL;", (now,),
            )
            connection.commit()
        return int(cursor.rowcount or 0)

    def get_task(self, task_id: str) -> AssistantTaskRecord | None:
        statement = "SELECT * FROM assistant_tasks WHERE id = ?;"
        with closing(self._connect()) as connection:
            row = connection.execute(statement, (task_id,)).fetchone()
        return self._row_to_task(row) if row is not None else None

    def recent_tasks(
        self,
        *,
        limit: int = 20,
        status: str | None = None,
        archived: bool | None = False,
    ) -> Sequence[AssistantTaskRecord]:
        params: list[object] = []
        clauses: list[str] = []
        if archived is not None:
            clauses.append("archived_at IS NOT NULL" if archived else "archived_at IS NULL")
        if status:
            clauses.append("status = ?")
            params.append(status)
        statement = f"""
SELECT * FROM assistant_tasks
{_render_where(clauses)}
ORDER BY created_at DESC, id DESC
LIMIT ?;
""".strip()
        with closing(self._connect()) as connection:
            rows = connection.execute(statement, tuple(params + [limit])).fetchall()
        return tuple(self._row_to_task(row) for row in rows)

    def claim_next_pending_task(self) -> AssistantTaskRecord | None:
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            connection.execute("BEGIN IMMEDIATE;")
            row = connection.execute(
                """
SELECT * FROM assistant_tasks
WHERE status = 'pending' AND archived_at IS NULL
ORDER BY created_at ASC, id ASC
LIMIT 1;
""".strip()
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            connection.execute(
                """
UPDATE assistant_tasks
SET status = 'running',
    updated_at = ?,
    started_at = COALESCE(started_at, ?),
    last_heartbeat_at = ?
WHERE id = ? AND status = 'pending';
""".strip(),
                (now, now, now, row["id"]),
            )
            connection.commit()
            claimed = connection.execute("SELECT * FROM assistant_tasks WHERE id = ?;", (row["id"],)).fetchone()
        return self._row_to_task(claimed) if claimed is not None else None

    def touch_task(self, task_id: str) -> AssistantTaskRecord | None:
        now = utc_now().isoformat()
        statement = """
UPDATE assistant_tasks
SET updated_at = ?, last_heartbeat_at = ?
WHERE id = ? AND status = 'running';
""".strip()
        with closing(self._connect()) as connection:
            cursor = connection.execute(statement, (now, now, task_id))
            connection.commit()
            if cursor.rowcount == 0:
                return None
            row = connection.execute("SELECT * FROM assistant_tasks WHERE id = ?;", (task_id,)).fetchone()
        return self._row_to_task(row) if row is not None else None

    def complete_task(
        self,
        task_id: str,
        *,
        session_id: str,
        user_turn_id: str,
        assistant_turn_id: str,
        result_summary: str,
    ) -> AssistantTaskRecord:
        now = utc_now().isoformat()
        statement = """
UPDATE assistant_tasks
SET status = 'completed',
    updated_at = ?,
    completed_at = ?,
    last_heartbeat_at = ?,
    session_id = ?,
    user_turn_id = ?,
    assistant_turn_id = ?,
    result_summary = ?,
    error_message = ''
WHERE id = ?;
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(
                statement,
                (now, now, now, session_id, user_turn_id, assistant_turn_id, result_summary, task_id),
            )
            connection.commit()
        return self.get_task(task_id)  # type: ignore[return-value]

    def fail_task(
        self,
        task_id: str,
        *,
        error_message: str,
    ) -> AssistantTaskRecord:
        now = utc_now().isoformat()
        statement = """
UPDATE assistant_tasks
SET status = 'failed',
    updated_at = ?,
    completed_at = ?,
    last_heartbeat_at = ?,
    error_message = ?
WHERE id = ?;
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(statement, (now, now, now, error_message.strip(), task_id))
            connection.commit()
        return self.get_task(task_id)  # type: ignore[return-value]

    def cancel_task(self, task_id: str) -> AssistantTaskRecord | None:
        now = utc_now().isoformat()
        statement = """
UPDATE assistant_tasks
SET status = 'cancelled',
    updated_at = ?,
    cancelled_at = ?,
    last_heartbeat_at = ?,
    error_message = ''
WHERE id = ? AND status IN ('draft', 'pending') AND archived_at IS NULL;
""".strip()
        with closing(self._connect()) as connection:
            cursor = connection.execute(statement, (now, now, now, task_id))
            connection.commit()
            if cursor.rowcount == 0:
                return None
            row = connection.execute("SELECT * FROM assistant_tasks WHERE id = ?;", (task_id,)).fetchone()
        return self._row_to_task(row) if row is not None else None

    def archive_task(self, task_id: str) -> AssistantTaskRecord | None:
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                "UPDATE assistant_tasks SET archived_at = ?, updated_at = ? "
                "WHERE id = ? AND archived_at IS NULL AND status != 'running';",
                (now, now, task_id),
            )
            connection.commit()
        return self.get_task(task_id) if cursor.rowcount else None

    def restore_task(self, task_id: str) -> AssistantTaskRecord | None:
        now = utc_now().isoformat()
        with closing(self._connect()) as connection:
            cursor = connection.execute(
                "UPDATE assistant_tasks SET archived_at = NULL, updated_at = ? "
                "WHERE id = ? AND archived_at IS NOT NULL;", (now, task_id),
            )
            connection.commit()
        return self.get_task(task_id) if cursor.rowcount else None

    def requeue_running_tasks(self) -> int:
        now = utc_now().isoformat()
        statement = """
UPDATE assistant_tasks
SET status = 'pending',
    updated_at = ?,
    started_at = NULL,
    completed_at = NULL,
    cancelled_at = NULL,
    last_heartbeat_at = NULL,
    error_message = '',
    session_id = NULL,
    user_turn_id = NULL,
    assistant_turn_id = NULL
WHERE status = 'running';
""".strip()
        with closing(self._connect()) as connection:
            cursor = connection.execute(statement, (now,))
            connection.commit()
        return int(cursor.rowcount or 0)

    def create_session(self, session_id: str, draft: ConversationSessionDraft) -> ConversationSessionRecord:
        started_at = draft.started_at or utc_now()
        statement = """
INSERT INTO conversation_sessions (id, started_at, ended_at, title, metadata_json)
VALUES (?, ?, ?, ?, ?);
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(
                statement,
                (
                    session_id,
                    started_at.isoformat(),
                    None,
                    draft.title.strip() or "New conversation",
                    json.dumps(draft.metadata, ensure_ascii=True),
                ),
            )
            connection.commit()
        return self.get_session(session_id)  # type: ignore[return-value]

    def end_session(self, session_id: str) -> None:
        statement = """
UPDATE conversation_sessions
SET ended_at = ?
WHERE id = ?;
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(statement, (utc_now().isoformat(), session_id))
            connection.commit()

    def update_session_title(self, session_id: str, title: str, *, preserve_title: bool = False) -> None:
        statement = """
UPDATE conversation_sessions
SET title = ?, metadata_json = ?
WHERE id = ?;
""".strip()
        with closing(self._connect()) as connection:
            row = connection.execute(
                "SELECT metadata_json FROM conversation_sessions WHERE id = ?", (session_id,),
            ).fetchone()
            if row is None:
                raise ValueError("Conversation session was not found.")
            metadata = json.loads(row[0])
            if preserve_title:
                metadata["preserve_title"] = True
            connection.execute(statement, (title.strip() or "Conversation", json.dumps(metadata), session_id))
            connection.commit()

    def add_turn(self, turn_id: str, draft: ConversationTurnDraft) -> ConversationTurnRecord:
        created_at = draft.created_at or utc_now()
        statement = """
INSERT INTO conversation_turns (
    id, session_id, speaker, text, language, turn_index, source_type, created_at, metadata_json
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(
                statement,
                (
                    turn_id,
                    draft.session_id,
                    draft.speaker,
                    draft.text,
                    draft.language,
                    draft.turn_index,
                    draft.source_type,
                    created_at.isoformat(),
                    json.dumps(draft.metadata, ensure_ascii=True),
                ),
            )
            connection.commit()
        return self._get_turn(turn_id)

    def add_knowledge_memory(self, memory_id: str, draft: KnowledgeMemoryDraft) -> KnowledgeMemoryRecord:
        created_at = draft.created_at or utc_now()
        updated_at = draft.updated_at or created_at
        statement = """
INSERT INTO knowledge_memory (
    id, memory_type, domain, title, content, summary, tags_json, source_type, source_ref,
    created_at, updated_at, importance_score
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(id) DO UPDATE SET
    memory_type = excluded.memory_type,
    domain = excluded.domain,
    title = excluded.title,
    content = excluded.content,
    summary = excluded.summary,
    tags_json = excluded.tags_json,
    source_type = excluded.source_type,
    source_ref = excluded.source_ref,
    updated_at = excluded.updated_at,
    importance_score = excluded.importance_score;
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(
                statement,
                (
                    memory_id,
                    draft.memory_type,
                    draft.domain,
                    draft.title,
                    draft.content,
                    draft.summary,
                    json.dumps(list(draft.tags), ensure_ascii=True),
                    draft.source_type,
                    draft.source_ref,
                    created_at.isoformat(),
                    updated_at.isoformat(),
                    float(draft.importance_score),
                ),
            )
            connection.commit()
        return self._get_knowledge_memory(memory_id)

    def add_response_event(self, event_id: str, draft: ResponseEventDraft) -> ResponseEventRecord:
        created_at = draft.created_at or utc_now()
        statement = """
INSERT INTO response_events (
    id, session_id, user_turn_id, assistant_turn_id, response_source, memory_hit_count,
    local_model_used, cloud_model_used, tool_used, confidence_score, created_at, metadata_json
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(
                statement,
                (
                    event_id,
                    draft.session_id,
                    draft.user_turn_id,
                    draft.assistant_turn_id,
                    draft.response_source,
                    draft.memory_hit_count,
                    draft.local_model_used,
                    draft.cloud_model_used,
                    draft.tool_used,
                    float(draft.confidence_score),
                    created_at.isoformat(),
                    json.dumps(draft.metadata, ensure_ascii=True),
                ),
            )
            connection.commit()
        return self._get_response_event(event_id)

    def add_tool_event(self, event_id: str, draft: ToolEventDraft) -> ToolEventRecord:
        created_at = draft.created_at or utc_now()
        statement = """
INSERT INTO tool_events (
    id, session_id, turn_id, tool_name, input_payload_json, output_payload_json, status, created_at
) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
""".strip()
        with closing(self._connect()) as connection:
            connection.execute(
                statement,
                (
                    event_id,
                    draft.session_id,
                    draft.turn_id,
                    draft.tool_name,
                    json.dumps(draft.input_payload, ensure_ascii=True),
                    json.dumps(draft.output_payload, ensure_ascii=True),
                    draft.status,
                    created_at.isoformat(),
                ),
            )
            connection.commit()
        return self._get_tool_event(event_id)

    def recent_sessions(self, limit: int = 20) -> Sequence[ConversationSessionRecord]:
        statement = """
SELECT * FROM conversation_sessions
ORDER BY started_at DESC
LIMIT ?;
""".strip()
        with closing(self._connect()) as connection:
            rows = connection.execute(statement, (limit,)).fetchall()
        return tuple(self._row_to_session(row) for row in rows)

    def get_session(self, session_id: str) -> ConversationSessionRecord | None:
        statement = "SELECT * FROM conversation_sessions WHERE id = ?;"
        with closing(self._connect()) as connection:
            row = connection.execute(statement, (session_id,)).fetchone()
        return self._row_to_session(row) if row is not None else None

    def get_session_turns(self, session_id: str) -> Sequence[ConversationTurnRecord]:
        statement = """
SELECT * FROM conversation_turns
WHERE session_id = ?
ORDER BY turn_index ASC, created_at ASC;
""".strip()
        with closing(self._connect()) as connection:
            rows = connection.execute(statement, (session_id,)).fetchall()
        return tuple(self._row_to_turn(row) for row in rows)

    def search_turns(
        self,
        text: str,
        *,
        language: str | None = None,
        speaker: str | None = None,
        limit: int = 20,
    ) -> Sequence[ConversationTurnRecord]:
        params: list[object] = []
        clauses: list[str] = []
        tokens = _tokenize(text)
        if tokens:
            token_clauses: list[str] = []
            for token in tokens:
                token_clauses.append("lower(text) LIKE ? ESCAPE '\\'")
                params.append(f"%{_escape_like(token)}%")
            clauses.append(f"({' OR '.join(token_clauses)})")
        if language:
            clauses.append("language = ?")
            params.append(language)
        if speaker:
            clauses.append("speaker = ?")
            params.append(speaker)
        statement = f"""
SELECT * FROM conversation_turns
{_render_where(clauses)}
ORDER BY created_at DESC
LIMIT ?;
""".strip()
        with closing(self._connect()) as connection:
            rows = connection.execute(statement, tuple(params + [limit])).fetchall()
        return tuple(self._row_to_turn(row) for row in rows)

    def search_knowledge_memory(
        self,
        text: str,
        *,
        limit: int = 20,
    ) -> Sequence[KnowledgeMemoryRecord]:
        params: list[object] = []
        clauses: list[str] = []
        tokens = _tokenize(text)
        if tokens:
            token_clauses: list[str] = []
            for token in tokens:
                pattern = f"%{_escape_like(token)}%"
                token_clauses.append(
                    "(lower(title) LIKE ? ESCAPE '\\' OR lower(summary) LIKE ? ESCAPE '\\' OR lower(content) LIKE ? ESCAPE '\\')"
                )
                params.extend((pattern, pattern, pattern))
            clauses.append(f"({' OR '.join(token_clauses)})")
        statement = f"""
SELECT * FROM knowledge_memory
{_render_where(clauses)}
ORDER BY importance_score DESC, updated_at DESC
LIMIT ?;
""".strip()
        with closing(self._connect()) as connection:
            rows = connection.execute(statement, tuple(params + [limit])).fetchall()
        return tuple(self._row_to_knowledge_memory(row) for row in rows)

    def recent_response_events(
        self,
        *,
        session_id: str | None = None,
        limit: int = 20,
    ) -> Sequence[ResponseEventRecord]:
        params: list[object] = []
        clauses: list[str] = []
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        statement = f"""
SELECT * FROM response_events
{_render_where(clauses)}
ORDER BY created_at DESC
LIMIT ?;
""".strip()
        with closing(self._connect()) as connection:
            rows = connection.execute(statement, tuple(params + [limit])).fetchall()
        return tuple(self._row_to_response_event(row) for row in rows)

    def recent_tool_events(
        self,
        *,
        session_id: str | None = None,
        limit: int = 20,
    ) -> Sequence[ToolEventRecord]:
        params: list[object] = []
        clauses: list[str] = []
        if session_id:
            clauses.append("session_id = ?")
            params.append(session_id)
        statement = f"""
SELECT * FROM tool_events
{_render_where(clauses)}
ORDER BY created_at DESC
LIMIT ?;
""".strip()
        with closing(self._connect()) as connection:
            rows = connection.execute(statement, tuple(params + [limit])).fetchall()
        return tuple(self._row_to_tool_event(row) for row in rows)

    def _bootstrap(self) -> None:
        self.config.database_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as connection:
            connection.execute("PRAGMA journal_mode=WAL;")
            connection.execute("PRAGMA synchronous=NORMAL;")
            for statement in build_sqlite_schema():
                connection.execute(statement)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(assistant_tasks);")}
            if "archived_at" not in columns:
                connection.execute("ALTER TABLE assistant_tasks ADD COLUMN archived_at TEXT;")
            connection.commit()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.config.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        return connection

    def _get_turn(self, turn_id: str) -> ConversationTurnRecord:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM conversation_turns WHERE id = ?;", (turn_id,)).fetchone()
        return self._row_to_turn(row)

    def _get_knowledge_memory(self, memory_id: str) -> KnowledgeMemoryRecord:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM knowledge_memory WHERE id = ?;", (memory_id,)).fetchone()
        return self._row_to_knowledge_memory(row)

    def _get_response_event(self, event_id: str) -> ResponseEventRecord:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM response_events WHERE id = ?;", (event_id,)).fetchone()
        return self._row_to_response_event(row)

    def _get_tool_event(self, event_id: str) -> ToolEventRecord:
        with closing(self._connect()) as connection:
            row = connection.execute("SELECT * FROM tool_events WHERE id = ?;", (event_id,)).fetchone()
        return self._row_to_tool_event(row)

    @staticmethod
    def _row_to_session(row: sqlite3.Row) -> ConversationSessionRecord:
        return ConversationSessionRecord(
            id=row["id"],
            started_at=datetime.fromisoformat(row["started_at"]),
            ended_at=datetime.fromisoformat(row["ended_at"]) if row["ended_at"] else None,
            title=row["title"],
            metadata=json.loads(row["metadata_json"]),
        )

    @staticmethod
    def _row_to_turn(row: sqlite3.Row) -> ConversationTurnRecord:
        return ConversationTurnRecord(
            id=row["id"],
            session_id=row["session_id"],
            speaker=row["speaker"],
            text=row["text"],
            language=row["language"],
            turn_index=int(row["turn_index"]),
            source_type=row["source_type"],
            created_at=datetime.fromisoformat(row["created_at"]),
            metadata=json.loads(row["metadata_json"]),
        )

    @staticmethod
    def _row_to_knowledge_memory(row: sqlite3.Row) -> KnowledgeMemoryRecord:
        return KnowledgeMemoryRecord(
            id=row["id"],
            memory_type=row["memory_type"],
            domain=row["domain"],
            title=row["title"],
            content=row["content"],
            summary=row["summary"],
            tags=tuple(json.loads(row["tags_json"])),
            source_type=row["source_type"],
            source_ref=row["source_ref"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            importance_score=float(row["importance_score"]),
        )

    @staticmethod
    def _row_to_response_event(row: sqlite3.Row) -> ResponseEventRecord:
        return ResponseEventRecord(
            id=row["id"],
            session_id=row["session_id"],
            user_turn_id=row["user_turn_id"],
            assistant_turn_id=row["assistant_turn_id"],
            response_source=row["response_source"],
            memory_hit_count=int(row["memory_hit_count"]),
            local_model_used=row["local_model_used"],
            cloud_model_used=row["cloud_model_used"],
            tool_used=row["tool_used"],
            confidence_score=float(row["confidence_score"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            metadata=json.loads(row["metadata_json"]),
        )

    @staticmethod
    def _row_to_tool_event(row: sqlite3.Row) -> ToolEventRecord:
        return ToolEventRecord(
            id=row["id"],
            session_id=row["session_id"],
            turn_id=row["turn_id"],
            tool_name=row["tool_name"],
            input_payload=json.loads(row["input_payload_json"]),
            output_payload=json.loads(row["output_payload_json"]),
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> AssistantTaskRecord:
        status = row["status"]
        if status not in ALLOWED_TASK_STATUSES:
            raise ValueError(f"Unknown task status stored in assistant_tasks: {status!r}")
        return AssistantTaskRecord(
            id=row["id"],
            title=row["title"],
            instructions_text=row["instructions_text"],
            preferred_language=row["preferred_language"],
            task_type=row["task_type"],
            status=status,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            started_at=datetime.fromisoformat(row["started_at"]) if row["started_at"] else None,
            completed_at=datetime.fromisoformat(row["completed_at"]) if row["completed_at"] else None,
            cancelled_at=datetime.fromisoformat(row["cancelled_at"]) if row["cancelled_at"] else None,
            last_heartbeat_at=datetime.fromisoformat(row["last_heartbeat_at"]) if row["last_heartbeat_at"] else None,
            session_id=row["session_id"],
            user_turn_id=row["user_turn_id"],
            assistant_turn_id=row["assistant_turn_id"],
            result_summary=row["result_summary"],
            error_message=row["error_message"],
            metadata=json.loads(row["metadata_json"]),
            archived_at=datetime.fromisoformat(row["archived_at"]) if row["archived_at"] else None,
        )


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _render_where(clauses: list[str]) -> str:
    if not clauses:
        return ""
    return "WHERE " + " AND ".join(clauses)


def _tokenize(value: str) -> tuple[str, ...]:
    tokens = tuple(dict.fromkeys(token.lower() for token in re.findall(r"[A-Za-z0-9]+", value)))
    if len(tokens) <= 24:
        return tokens
    return tuple(dict.fromkeys((*tokens[:12], *tokens[-12:])))
