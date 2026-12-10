from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
import tempfile
import unittest

from genie_assistant.memory import AssistantTaskDraft, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.prompt_library_service import (
    VoiceMemoryPromptLibraryService,
    build_prompt_execution_index,
)
from voice_memory_app.memory import ConversationEntry, SQLiteConversationStore, SQLiteConversationStoreConfig


class PromptLibraryServiceTests(unittest.TestCase):
    def test_add_prompt_persists_in_genie_state_without_creating_voice_memory(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            voice_path = Path(tmp_dir) / "voice_memory.db"
            state_path = Path(tmp_dir) / "genie_state.db"
            store = SQLiteConversationStore(SQLiteConversationStoreConfig(database_path=voice_path))
            service = VoiceMemoryPromptLibraryService(voice_path, state_database_path=state_path)

            prompt = service.add_prompt("  Review the latest backtest  ", title="Backtest review")
            reopened = VoiceMemoryPromptLibraryService(voice_path, state_database_path=state_path)

            self.assertTrue(prompt.id.startswith("genie-prompt-"))
            self.assertEqual(reopened.recent_prompts()[0].title, "Backtest review")
            self.assertEqual(reopened.recent_prompts()[0].text, "Review the latest backtest")
            self.assertEqual(store.recent(limit=10), ())
            with self.assertRaises(ValueError):
                service.add_prompt("  ")

    def test_recent_prompts_reads_voice_memory_prompt_records(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            database_path = Path(tmp_dir) / "voice_memory.db"
            store = SQLiteConversationStore(SQLiteConversationStoreConfig(database_path=database_path))
            store.save(
                ConversationEntry(
                    id="prompt-001",
                    session_id="voice-session-001",
                    timestamp=datetime(2026, 3, 15, 8, 0, tzinfo=UTC),
                    user_text=(
                        "You are a highly skilled senior Python developer.\n\n"
                        "Here is what I need:\n\n"
                        "Add a prompt library panel to the GUI.\n\n"
                        "Please keep the implementation consistent with the current project structure."
                    ),
                    language="en",
                    source_type="prompt",
                    tags=("prompt", "english"),
                    created_at=datetime(2026, 3, 15, 8, 1, tzinfo=UTC),
                )
            )

            prompts = VoiceMemoryPromptLibraryService(database_path).recent_prompts(limit=10)

        self.assertEqual(len(prompts), 1)
        self.assertEqual(prompts[0].id, "prompt-001")
        self.assertEqual(prompts[0].session_id, "voice-session-001")
        self.assertEqual(prompts[0].title, "Add a prompt library panel to the GUI.")
        self.assertEqual(prompts[0].language, "en")

    def test_build_prompt_execution_index_uses_latest_task_for_prompt(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            repository.create_task(
                "task-001",
                AssistantTaskDraft(
                    title="First prompt execution",
                    instructions_text="Run prompt one.",
                    preferred_language="en",
                    task_type="voice_memory_prompt",
                    metadata={"voice_memory_prompt_id": "prompt-001"},
                    created_at=datetime(2026, 3, 15, 9, 0, tzinfo=UTC),
                ),
            )
            repository.create_task(
                "task-002",
                AssistantTaskDraft(
                    title="Second prompt execution",
                    instructions_text="Run prompt one again.",
                    preferred_language="en",
                    task_type="voice_memory_prompt",
                    metadata={"voice_memory_prompt_id": "prompt-001"},
                    created_at=datetime(2026, 3, 15, 9, 5, tzinfo=UTC),
                ),
            )

            tasks = repository.recent_tasks(limit=10)
            index = build_prompt_execution_index(tasks)

        self.assertEqual(set(index), {"prompt-001"})
        self.assertEqual(index["prompt-001"].task_id, "task-002")
        self.assertEqual(index["prompt-001"].status, "pending")

    def test_archive_and_restore_keep_voice_memory_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            voice_path = Path(tmp_dir) / "voice_memory.db"
            state_path = Path(tmp_dir) / "genie_assistant.db"
            store = SQLiteConversationStore(SQLiteConversationStoreConfig(database_path=voice_path))
            first = ConversationEntry(
                id="older", session_id="session", timestamp=datetime(2026, 3, 15, tzinfo=UTC),
                user_text="Older prompt", language="en", source_type="prompt", tags=("prompt",),
                created_at=datetime(2026, 3, 15, tzinfo=UTC),
            )
            store.save(first)
            store.save(replace(first, id="newer", user_text="Newer prompt",
                               timestamp=first.timestamp + timedelta(minutes=1)))
            service = VoiceMemoryPromptLibraryService(voice_path, state_database_path=state_path)
            self.assertFalse(service.archive_prompt("missing"))
            self.assertTrue(service.archive_prompt("newer"))
            self.assertFalse(service.archive_prompt("newer"))
            self.assertEqual([item.id for item in service.recent_prompts(limit=1)], ["older"])
            self.assertEqual([item.id for item in service.recent_prompts(archived=True)], ["newer"])
            reopened = VoiceMemoryPromptLibraryService(voice_path, state_database_path=state_path)
            self.assertEqual([item.id for item in reopened.recent_prompts(archived=True)], ["newer"])
            self.assertTrue(reopened.restore_prompt("newer"))
            self.assertFalse(reopened.restore_prompt("newer"))
            self.assertEqual([item.id for item in reopened.recent_prompts()], ["newer", "older"])
            self.assertEqual(len(store.recent(limit=10)), 2)

    def test_edit_persists_in_genie_state_and_preserves_voice_memory(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            voice_path = Path(tmp_dir) / "voice_memory.db"
            state_path = Path(tmp_dir) / "genie_state.db"
            store = SQLiteConversationStore(SQLiteConversationStoreConfig(database_path=voice_path))
            store.save(ConversationEntry(
                id="prompt-1", session_id="session", timestamp=datetime(2026, 3, 15, tzinfo=UTC),
                user_text="Original text", language="en", source_type="prompt", tags=("prompt",),
                created_at=datetime(2026, 3, 15, tzinfo=UTC),
            ))
            service = VoiceMemoryPromptLibraryService(voice_path, state_database_path=state_path)
            self.assertFalse(service.edit_prompt("missing", "Other text"))
            with self.assertRaises(ValueError):
                service.edit_prompt("prompt-1", "  ")
            self.assertTrue(service.edit_prompt("prompt-1", "  Revised instructions  "))
            reopened = VoiceMemoryPromptLibraryService(voice_path, state_database_path=state_path)
            self.assertEqual(reopened.recent_prompts()[0].text, "Revised instructions")
            self.assertEqual(reopened.recent_prompts()[0].title, "Revised instructions")
            self.assertEqual(store.recent(limit=10)[0].user_text, "Original text")
            self.assertTrue(reopened.archive_prompt("prompt-1"))
            self.assertFalse(reopened.edit_prompt("prompt-1", "New text"))
            self.assertEqual(reopened.recent_prompts(archived=True)[0].text, "Revised instructions")
            self.assertTrue(reopened.restore_prompt("prompt-1"))
            self.assertEqual(reopened.recent_prompts()[0].text, "Revised instructions")


if __name__ == "__main__":
    unittest.main()
