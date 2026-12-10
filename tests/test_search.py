from contextlib import closing
from datetime import UTC, datetime
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from genie_assistant.memory import (
    ConversationSessionDraft,
    ConversationTurnDraft,
    KnowledgeMemoryDraft,
    MemorySearchEngine,
    SQLiteAssistantStore,
    SQLiteAssistantStoreConfig,
)
from genie_assistant.memory.memory_search import _is_low_value_memory_text


class GenieAssistantSearchTests(unittest.TestCase):
    def test_pasted_log_with_many_terms_does_not_overflow_sqlite_expression(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            repository.add_knowledge_memory(
                "memory-long-query",
                KnowledgeMemoryDraft(
                    memory_type="research_note", domain="research",
                    title="Absorption note", content="Absorption near reclaim.",
                    summary="Absorption near reclaim.", tags=(),
                    source_type="manual", source_ref=None,
                ),
            )
            log = "absorption " + " ".join(f"event{index}" for index in range(1400)) + " reclaim"
            hits = MemorySearchEngine(repository).search(log)
            direct = repository.search_knowledge_memory(log)
            turns = repository.search_turns(log)
        self.assertEqual(hits[0].record_id, "memory-long-query")
        self.assertEqual(direct[0].id, "memory-long-query")
        self.assertEqual(turns, ())

    def test_voice_memory_archive_path_uses_existing_data_setting(self):
        from genie_assistant.app import _voice_memory_database_path

        with tempfile.TemporaryDirectory() as tmp_dir:
            with patch.dict(os.environ, {
                "VOICE_MEMORY_APP_DATA_DIR": tmp_dir,
                "GENIE_VOICE_MEMORY_DB_PATH": "",
            }):
                self.assertEqual(_voice_memory_database_path(), Path(tmp_dir) / "voice_memory.db")
            explicit = Path(tmp_dir) / "older.db"
            with patch.dict(os.environ, {
                "VOICE_MEMORY_APP_DATA_DIR": tmp_dir,
                "GENIE_VOICE_MEMORY_DB_PATH": str(explicit),
            }):
                self.assertEqual(_voice_memory_database_path(), explicit)

    def test_voice_memory_archive_uses_saved_copy_when_project_archive_is_absent(self):
        from genie_assistant.app import _voice_memory_database_path

        with tempfile.TemporaryDirectory() as tmp_dir:
            module_path = Path(tmp_dir) / "genie_assistant" / "app.py"
            saved_archive = module_path.parent / "data" / "voice_memory_archive.db"
            saved_archive.parent.mkdir(parents=True)
            saved_archive.touch()
            with patch.dict(os.environ, {
                "VOICE_MEMORY_APP_DATA_DIR": "", "GENIE_VOICE_MEMORY_DB_PATH": "",
            }), patch("genie_assistant.app.__file__", str(module_path)), patch(
                "genie_assistant.app._project_root", return_value=Path(tmp_dir)
            ):
                self.assertEqual(_voice_memory_database_path(), saved_archive)

    def test_voice_memory_archive_is_read_without_import_or_prompt_replay(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            archive_path = Path(tmp_dir) / "voice_memory.db"
            with closing(sqlite3.connect(archive_path)) as archive:
                archive.execute(
                    "CREATE TABLE conversation_memory (id TEXT, session_id TEXT, timestamp TEXT, "
                    "user_text TEXT, language TEXT, source_type TEXT)"
                )
                archive.executemany(
                    "INSERT INTO conversation_memory VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        ("old-1", "session-old", "2026-01-01", "I worked on Lotus research.", "en", "speech"),
                        ("old-prompt", "session-old", "2026-01-02", "Improve my memory prompt.", "en", "prompt"),
                    ],
                )
                archive.commit()
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            search = MemorySearchEngine(repository, voice_memory_database_path=archive_path)
            hits = search.search("Lotus research")
            prompt_hits = search.search("memory prompt")
            broad_recall = search.search("What do you remember about me?")
            with closing(sqlite3.connect(archive_path)) as archive:
                archived_count = archive.execute(
                    "SELECT COUNT(*) FROM conversation_memory"
                ).fetchone()[0]
        self.assertEqual(hits[0].source_kind, "voice_memory")
        self.assertIn("Lotus", hits[0].content)
        self.assertFalse(prompt_hits)
        self.assertEqual(broad_recall[0].source_kind, "voice_memory")
        self.assertEqual(archived_count, 2)

    def test_previous_user_statement_is_retrieved_but_small_talk_is_not(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            session = repository.create_session(
                "session-personal", ConversationSessionDraft(title="Personal", metadata={})
            )
            repository.add_turn(
                "turn-personal",
                ConversationTurnDraft(
                    session_id=session.id, speaker="user", text="My preferred name is Swayam.",
                    language="en", turn_index=1, source_type="stt", metadata={},
                ),
            )
            search = MemorySearchEngine(repository)
            hits = search.search("What is my preferred name?")
            casual = search.search("can you")
        self.assertEqual(hits[0].source_kind, "conversation_turn")
        self.assertEqual(hits[0].metadata["speaker"], "user")
        self.assertIn("Swayam", hits[0].content)
        self.assertFalse(casual)

    def test_specific_personal_recall_excludes_unrelated_saved_facts(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            for memory_id, content in (
                ("name", "My preferred name is Swayam."),
                ("city", "I live in Dhaka."),
            ):
                repository.add_knowledge_memory(
                    memory_id,
                    KnowledgeMemoryDraft(
                        memory_type="personal_fact", domain="personal", title=content,
                        content=content, summary=content, tags=("personal",),
                        source_type="user", source_ref=None, importance_score=1.0,
                    ),
                )
            search = MemorySearchEngine(repository)
            specific = search.search("What do you remember about my preferred name?")
            broad = search.search("What do you remember about me?")

        self.assertEqual([hit.record_id for hit in specific], ["name"])
        self.assertEqual({hit.record_id for hit in broad}, {"name", "city"})

    def test_false_no_audio_reply_is_not_reused_as_memory(self):
        self.assertTrue(_is_low_value_memory_text("I can read your messages, but I can't hear audio here."))
        self.assertFalse(_is_low_value_memory_text("I heard your question about today's schedule."))

    def test_memory_search_combines_knowledge_and_turns(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            session = repository.create_session(
                "session-001",
                ConversationSessionDraft(
                    title="Search session",
                    metadata={},
                    started_at=datetime(2026, 3, 14, 22, 0, tzinfo=UTC),
                ),
            )
            repository.add_turn(
                "turn-001",
                ConversationTurnDraft(
                    session_id=session.id,
                    speaker="assistant",
                    text="Absorption confirmed near the reclaim.",
                    language="en",
                    turn_index=1,
                    source_type="local_llm",
                    metadata={},
                    created_at=datetime(2026, 3, 14, 22, 0, tzinfo=UTC),
                ),
            )
            repository.add_knowledge_memory(
                "memory-001",
                KnowledgeMemoryDraft(
                    memory_type="research_note",
                    domain="market_structure",
                    title="Absorption note",
                    content="Absorption near a reclaim often confirms stronger reversals.",
                    summary="Absorption near reclaim confirms reversals.",
                    tags=("absorption", "research"),
                    source_type="manual",
                    source_ref=None,
                    importance_score=0.9,
                    created_at=datetime(2026, 3, 14, 22, 1, tzinfo=UTC),
                    updated_at=datetime(2026, 3, 14, 22, 1, tzinfo=UTC),
                ),
            )

            hits = MemorySearchEngine(repository).search("absorption reclaim", limit=10)

        self.assertGreaterEqual(len(hits), 2)
        self.assertEqual(hits[0].source_kind, "knowledge_memory")
        self.assertTrue(any(hit.source_kind == "conversation_turn" for hit in hits))

    def test_memory_search_ignores_conversation_memory_and_fallback_assistant_turns(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            session = repository.create_session(
                "session-002",
                ConversationSessionDraft(
                    title="Filtered session",
                    metadata={},
                    started_at=datetime(2026, 3, 14, 22, 10, tzinfo=UTC),
                ),
            )
            repository.add_turn(
                "turn-002",
                ConversationTurnDraft(
                    session_id=session.id,
                    speaker="assistant",
                    text="Based on stored memory: noisy fallback answer",
                    language="en",
                    turn_index=1,
                    source_type="memory",
                    metadata={},
                    created_at=datetime(2026, 3, 14, 22, 10, tzinfo=UTC),
                ),
            )
            repository.add_knowledge_memory(
                "memory-002",
                KnowledgeMemoryDraft(
                    memory_type="assistant_reply",
                    domain="conversation",
                    title="Noisy fallback memory",
                    content="Based on stored memory: noisy fallback answer",
                    summary="Noisy fallback answer",
                    tags=("conversation", "memory"),
                    source_type="memory",
                    source_ref="turn-002",
                    importance_score=0.8,
                    created_at=datetime(2026, 3, 14, 22, 10, tzinfo=UTC),
                    updated_at=datetime(2026, 3, 14, 22, 10, tzinfo=UTC),
                ),
            )

            hits = MemorySearchEngine(repository).search("fallback memory", limit=10)

        self.assertFalse(hits)

    def test_memory_search_ignores_corrupted_mixed_script_entries(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            session = repository.create_session(
                "session-003",
                ConversationSessionDraft(
                    title="Corrupted session",
                    metadata={},
                    started_at=datetime(2026, 3, 14, 22, 20, tzinfo=UTC),
                ),
            )
            repository.add_turn(
                "turn-003",
                ConversationTurnDraft(
                    session_id=session.id,
                    speaker="assistant",
                    text="বলব Province�଴ିପবସবସবିসবି regime",
                    language="bn",
                    turn_index=1,
                    source_type="local_llm",
                    metadata={},
                    created_at=datetime(2026, 3, 14, 22, 20, tzinfo=UTC),
                ),
            )
            repository.add_knowledge_memory(
                "memory-003",
                KnowledgeMemoryDraft(
                    memory_type="assistant_reply",
                    domain="conversation",
                    title="Corrupted answer",
                    content="বর� targetingমাাবর সবাব াামনবববฤ আবর",
                    summary="বর� targetingমাাবর সবাব",
                    tags=("conversation", "bn"),
                    source_type="local_llm",
                    source_ref="turn-003",
                    importance_score=0.8,
                    created_at=datetime(2026, 3, 14, 22, 20, tzinfo=UTC),
                    updated_at=datetime(2026, 3, 14, 22, 20, tzinfo=UTC),
                ),
            )

            hits = MemorySearchEngine(repository).search("province regime", limit=10)

        self.assertFalse(hits)

    def test_memory_search_ignores_cjk_corrupted_entries(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            session = repository.create_session(
                "session-004",
                ConversationSessionDraft(
                    title="CJK corrupted session",
                    metadata={},
                    started_at=datetime(2026, 3, 14, 22, 30, tzinfo=UTC),
                ),
            )
            repository.add_turn(
                "turn-004",
                ConversationTurnDraft(
                    session_id=session.id,
                    speaker="assistant",
                    text="我會不會..爸爸呀 Songsí",
                    language="bn",
                    turn_index=1,
                    source_type="local_llm",
                    metadata={},
                    created_at=datetime(2026, 3, 14, 22, 30, tzinfo=UTC),
                ),
            )

            hits = MemorySearchEngine(repository).search("Songsi baba", limit=10)

        self.assertFalse(hits)


if __name__ == "__main__":
    unittest.main()
