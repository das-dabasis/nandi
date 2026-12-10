from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock

from genie_assistant.actions import ActionRouter
from genie_assistant.conversation import ContextManager, ResponseGenerator, ResponseRouter, TurnOrchestrator
from genie_assistant.development.screen_context import DevelopmentScreenContext
from genie_assistant.llm import LLMProvider
from genie_assistant.memory import MemorySearchEngine, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.memory_service import AssistantMemoryService
from genie_assistant.services.text_chat_service import TextChatService


class _UnusedProvider(LLMProvider):
    provider_name = "unused"

    def generate(self, request):
        raise AssertionError("Screen questions must not call the model")


class DevelopmentScreenTests(unittest.TestCase):
    def test_screen_question_uses_current_snapshot_without_running_development(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(
                database_path=Path(directory) / "assistant.db"))
            memory = AssistantMemoryService(repository)
            screen = DevelopmentScreenContext()
            coordinator = Mock()
            orchestrator = TurnOrchestrator(
                memory_service=memory, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(), local_provider=_UnusedProvider(),
                    cloud_provider=None, action_router=ActionRouter(actions=())),
                development_coordinator=coordinator, development_screen=screen,
            )
            service = TextChatService(memory_service=memory, orchestrator=orchestrator)
            screen.update({"visible": True, "status": "READY",
                           "selected_task": {"title": "First task", "status": "idea"},
                           "tasks": [{"title": "First task", "status": "idea"}],
                           "controls": [{"label": "Run button (Send)", "visible": True, "enabled": False}],
                           "labels": ["Development"]})
            first = service.send_message(text="Which task is selected, and is the Run button visible and enabled?",
                                         language_preference="English", development_mode=True)
            self.assertEqual(first.response_source, "development_screen")
            self.assertIn("Selected task: First task (idea)", first.answer_text)
            self.assertIn("Run button (Send): visible=true, enabled=false", first.answer_text)
            screen.update({"visible": True, "status": "RUNNING",
                           "selected_task": {"title": "Second task", "status": "approved"},
                           "tasks": [], "controls": [{"label": "Run button (Send)",
                                                     "visible": False, "enabled": False}], "labels": []})
            second = service.send_message(text="What is on screen?", language_preference="English",
                                          session_id=first.session_id, development_mode=True)
            self.assertIn("Selected task: Second task (approved)", second.answer_text)
            self.assertIn("visible=false, enabled=false", second.answer_text)
            coordinator.handle.assert_not_called()

    def test_hidden_development_window_does_not_report_stale_controls(self):
        screen = DevelopmentScreenContext()
        screen.update({"visible": True, "selected_task": {"title": "Old", "status": "idea"}})
        screen.update({"visible": False})
        self.assertIn("not currently visible", screen.answer("What is on screen?"))

    def test_unavailable_stale_loading_and_error_feeds_do_not_claim_controls(self):
        screen = DevelopmentScreenContext(max_age_seconds=0.01)
        self.assertIn("unavailable", screen.answer("Which buttons are visible?"))
        screen.update({"visible": True, "loading": True})
        self.assertIn("loading", screen.answer("Which buttons are visible?"))
        screen.update({"visible": True, "error": "Task list failed to load"})
        self.assertIn("Task list failed to load", screen.answer("Which buttons are visible?"))
        screen.update({"visible": True, "selected_task": {"title": "Old", "status": "idea"},
                       "controls": [{"label": "Approve", "visible": True, "enabled": True}]})
        time.sleep(0.02)
        answer = screen.answer("Which buttons are visible?")
        self.assertIn("stale", answer)
        self.assertNotIn("Approve", answer)
