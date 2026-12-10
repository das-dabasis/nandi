from datetime import UTC, datetime
from pathlib import Path
import tempfile
import sqlite3
from contextlib import closing
import unittest

from genie_assistant.memory import (
    AssistantTaskDraft,
    ConversationSessionDraft,
    ConversationTurnDraft,
    KnowledgeMemoryDraft,
    ResponseEventDraft,
    SQLiteAssistantStore,
    SQLiteAssistantStoreConfig,
    ToolEventDraft,
)
from genie_assistant.memory.sqlite_store import build_sqlite_schema


class GenieAssistantMemoryTests(unittest.TestCase):
    def test_renamed_session_title_persists_with_manual_title_marker(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "genie_assistant.db"
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=path))
            repository.create_session("chat-1", ConversationSessionDraft(
                title="New conversation", metadata={"conversation_mode": "voice"},
            ))
            repository.update_session_title("chat-1", "Faizabad conversation", preserve_title=True)

            reopened = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=path))
            session = reopened.get_session("chat-1")
            self.assertEqual(session.title, "Faizabad conversation")
            self.assertTrue(session.metadata["preserve_title"])
            self.assertEqual(session.metadata["conversation_mode"], "voice")
            self.assertEqual(reopened.recent_sessions()[0].id, "chat-1")

    def test_task_archive_migrates_existing_database_and_preserves_status(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "genie_assistant.db"
            with closing(sqlite3.connect(path)) as connection:
                for statement in build_sqlite_schema():
                    connection.execute(statement.replace("    metadata_json TEXT NOT NULL,\n    archived_at TEXT", "    metadata_json TEXT NOT NULL"))
                connection.commit()
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=path))
            draft = AssistantTaskDraft(title="Saved", instructions_text="Do work", preferred_language="en")
            saved = repository.create_task("task-1", draft, status="draft")
            pending = repository.create_task("task-2", draft, status="pending")
            self.assertIsNone(saved.archived_at)
            self.assertEqual(repository.archive_task(saved.id).status, "draft")
            self.assertIsNotNone(repository.archive_task(pending.id).archived_at)
            self.assertEqual([task.id for task in repository.recent_tasks()], [])
            self.assertEqual({task.id for task in repository.recent_tasks(archived=True)}, {"task-1", "task-2"})
            self.assertEqual({task.id for task in repository.recent_tasks(archived=None)}, {"task-1", "task-2"})
            self.assertIsNone(repository.claim_next_pending_task())
            self.assertIsNone(repository.queue_draft_task(saved.id))
            self.assertEqual(repository.queue_all_draft_tasks(), 0)
            self.assertEqual(repository.restore_task(pending.id).status, "pending")
            self.assertEqual(repository.claim_next_pending_task().id, pending.id)
            self.assertIsNone(repository.archive_task(pending.id))
            self.assertEqual(repository.restore_task(saved.id).status, "draft")
            self.assertEqual(repository.queue_draft_task(saved.id).status, "pending")

    def test_store_session_turns_memory_and_events(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            session = repository.create_session(
                "session-001",
                ConversationSessionDraft(
                    title="Morning session",
                    metadata={"language_preference": "en"},
                    started_at=datetime(2026, 3, 14, 21, 0, tzinfo=UTC),
                ),
            )
            user_turn = repository.add_turn(
                "turn-001",
                ConversationTurnDraft(
                    session_id=session.id,
                    speaker="user",
                    text="What do you remember about liquidity sweeps?",
                    language="en",
                    turn_index=1,
                    source_type="stt",
                    metadata={},
                    created_at=datetime(2026, 3, 14, 21, 1, tzinfo=UTC),
                ),
            )
            assistant_turn = repository.add_turn(
                "turn-002",
                ConversationTurnDraft(
                    session_id=session.id,
                    speaker="assistant",
                    text="Stored memory says liquidity sweeps often precede reversal entries.",
                    language="en",
                    turn_index=2,
                    source_type="memory",
                    metadata={"response_source": "memory"},
                    created_at=datetime(2026, 3, 14, 21, 1, tzinfo=UTC),
                ),
            )
            memory_entry = repository.add_knowledge_memory(
                "memory-001",
                KnowledgeMemoryDraft(
                    memory_type="assistant_reply",
                    domain="conversation",
                    title="Liquidity sweep memory",
                    content="Liquidity sweeps often precede reversal entries.",
                    summary="Liquidity sweeps often precede reversals.",
                    tags=("conversation", "liquidity"),
                    source_type="memory",
                    source_ref=assistant_turn.id,
                    importance_score=0.8,
                    created_at=datetime(2026, 3, 14, 21, 1, tzinfo=UTC),
                    updated_at=datetime(2026, 3, 14, 21, 1, tzinfo=UTC),
                ),
            )
            repository.add_response_event(
                "response-001",
                ResponseEventDraft(
                    session_id=session.id,
                    user_turn_id=user_turn.id,
                    assistant_turn_id=assistant_turn.id,
                    response_source="memory",
                    memory_hit_count=2,
                    local_model_used=None,
                    cloud_model_used=None,
                    tool_used=None,
                    confidence_score=0.82,
                    metadata={"memory_hit_ids": ["memory-001"]},
                    created_at=datetime(2026, 3, 14, 21, 1, tzinfo=UTC),
                ),
            )
            repository.add_tool_event(
                "tool-001",
                ToolEventDraft(
                    session_id=session.id,
                    turn_id=user_turn.id,
                    tool_name="file_action",
                    input_payload={"path": "README.md"},
                    output_payload={"status": "ok"},
                    status="success",
                    created_at=datetime(2026, 3, 14, 21, 2, tzinfo=UTC),
                ),
            )

            loaded_session = repository.get_session(session.id)
            loaded_turns = repository.get_session_turns(session.id)
            loaded_memory = repository.search_knowledge_memory("liquidity", limit=10)
            loaded_events = repository.recent_response_events(session_id=session.id, limit=10)
            loaded_tool_events = repository.recent_tool_events(session_id=session.id, limit=10)

        self.assertIsNotNone(loaded_session)
        self.assertEqual(loaded_session.title, "Morning session")
        self.assertEqual(len(loaded_turns), 2)
        self.assertEqual(loaded_turns[1].source_type, "memory")
        self.assertEqual(len(loaded_memory), 1)
        self.assertEqual(memory_entry.title, "Liquidity sweep memory")
        self.assertEqual(len(loaded_events), 1)
        self.assertEqual(loaded_events[0].response_source, "memory")
        self.assertEqual(len(loaded_tool_events), 1)

    def test_store_and_update_assistant_tasks(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            created = repository.create_task(
                "task-001",
                AssistantTaskDraft(
                    title="Queued task",
                    instructions_text="Analyze the current market structure.",
                    preferred_language="en",
                    task_type="structured_prompt",
                    metadata={"source": "ui"},
                    created_at=datetime(2026, 3, 15, 9, 0, tzinfo=UTC),
                ),
            )
            claimed = repository.claim_next_pending_task()
            touched = repository.touch_task("task-001")
            completed = repository.complete_task(
                "task-001",
                session_id="session-task-001",
                user_turn_id="turn-user-001",
                assistant_turn_id="turn-assistant-001",
                result_summary="Task completed successfully.",
            )
            cancelled = repository.create_task(
                "task-002",
                AssistantTaskDraft(
                    title="Cancelled task",
                    instructions_text="Do not run this task.",
                    preferred_language="en",
                    created_at=datetime(2026, 3, 15, 9, 5, tzinfo=UTC),
                ),
            )
            cancelled = repository.cancel_task(cancelled.id)
            recent_tasks = repository.recent_tasks(limit=10)

        self.assertEqual(created.status, "pending")
        self.assertIsNotNone(claimed)
        assert claimed is not None
        self.assertEqual(claimed.status, "running")
        self.assertIsNotNone(touched)
        assert touched is not None
        self.assertEqual(completed.status, "completed")
        self.assertEqual(completed.session_id, "session-task-001")
        self.assertEqual(completed.assistant_turn_id, "turn-assistant-001")
        self.assertEqual(completed.result_summary, "Task completed successfully.")
        self.assertIsNotNone(cancelled)
        assert cancelled is not None
        self.assertEqual(cancelled.status, "cancelled")
        self.assertEqual(len(recent_tasks), 2)

    def test_saved_tasks_require_assignment_and_survive_reopen(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            config = SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "tasks.db")
            repository = SQLiteAssistantStore(config)
            draft = AssistantTaskDraft(
                title="Saved work", instructions_text="Inspect the logs", preferred_language="en",
            )
            repository.create_task("one", draft, status="draft")
            repository.create_task("two", draft, status="draft")
            self.assertIsNone(repository.claim_next_pending_task())
            self.assertEqual(repository.queue_draft_task("one").status, "pending")
            self.assertIsNone(repository.queue_draft_task("one"))
            self.assertEqual(repository.cancel_task("two").status, "cancelled")
            self.assertEqual(repository.queue_all_draft_tasks(), 0)
            self.assertEqual(repository.claim_next_pending_task().id, "one")
            reopened = SQLiteAssistantStore(config)
            self.assertEqual(reopened.get_task("one").status, "running")
            self.assertEqual(reopened.get_task("two").status, "cancelled")


if __name__ == "__main__":
    unittest.main()
