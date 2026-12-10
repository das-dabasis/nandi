from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from genie_assistant.actions import ActionRouter
from genie_assistant.conversation import ContextManager, ResponseGenerator, ResponseRouter, TurnOrchestrator
from genie_assistant.development.coordinator import DevelopmentCoordinator, classify_development_request
from genie_assistant.development.store import DevelopmentStore
from genie_assistant.memory import MemorySearchEngine, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.memory_service import AssistantMemoryService
from genie_assistant.services.text_chat_service import TextChatService


class DevelopmentFlowTests(unittest.TestCase):
    def test_blocked_inspection_is_reported_as_failed_even_for_old_records(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = DevelopmentStore(root / "state.db", root)
            coordinator = DevelopmentCoordinator(store, object())
            answer = "I couldn’t inspect the project: the read-only filesystem policy blocked the listing."
            old = store.start_work("old", "genie", "Inspect project", "inspection")
            store.finish_work(old.id, success=True, summary=answer)
            status = coordinator.handle(session_id="status", project_id="genie", request="Where are we?")
            self.assertIn("inspection work (failed)", status.answer)
            with patch("genie_assistant.development.coordinator.run_codex", return_value=answer):
                result = coordinator.handle(session_id="new", project_id="genie", request="Find the read me")
            self.assertFalse(result.success)
            self.assertEqual(store.latest_work("genie").status, "failed")

    def test_stale_catalog_entry_cannot_start_codex(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            other = root / "Other"
            other.mkdir()
            store = DevelopmentStore(root / "state.db", root)
            project = store.add_project(other)
            store.allowed_roots = {root.resolve()}
            coordinator = DevelopmentCoordinator(store, object())
            with patch("genie_assistant.development.coordinator.run_codex") as runner:
                result = coordinator.handle(session_id="test", project_id=project.id,
                                            request="Inspect the project")
            self.assertFalse(result.success)
            runner.assert_not_called()

    def test_file_question_and_conversation_use_selected_project_and_live_events(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "KamaSutra"
            project.mkdir()
            (project / "AGENTS.md").write_text("Use unittest.", encoding="utf-8")
            database = root / "state.db"
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database))
            memory = AssistantMemoryService(repository)
            store = DevelopmentStore(database, root)
            selected = store.add_project(project)
            coordinator = DevelopmentCoordinator(store, object())
            orchestrator = TurnOrchestrator(
                memory_service=memory, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory),
                response_router=ResponseRouter(generator=ResponseGenerator(), local_provider=None,
                                               cloud_provider=None, action_router=ActionRouter(actions=())),
                development_coordinator=coordinator,
            )
            service = TextChatService(memory_service=memory, orchestrator=orchestrator)
            events = []

            def codex(prompt, **kwargs):
                self.assertEqual(kwargs["cwd"], project)
                self.assertTrue(kwargs["project_access"])
                self.assertIn("Authoritative workspace root for this turn: " + str(project), prompt)
                self.assertIn("AGENTS.md", prompt)
                self.assertIn("ADENT.MD", prompt)
                kwargs["on_event"]({"kind": "command", "summary": "Checking project files", "details": {}})
                return "AGENTS.md exists in the selected project."

            with patch("genie_assistant.development.coordinator.run_codex", side_effect=codex) as runner:
                first = service.send_message(text="Is there any ADENT.MD file ?", language_preference="English",
                    development_mode=True, project_id=selected.id, on_development_event=events.append)
                second = service.send_message(text="I want to understand the sound button", language_preference="English",
                    development_mode=True, project_id=selected.id, session_id=first.session_id,
                    on_development_event=events.append)
            self.assertEqual(runner.call_count, 2)
            self.assertEqual(first.response_source, "development_inspection")
            self.assertEqual(second.response_source, "development_inspection")
            self.assertIn("command", {event.kind for event in events})
            self.assertGreaterEqual(len(store.recent_events(first.session_id)), 8)

    def test_file_existence_wording_routes_to_inspection(self):
        for text in ("Is there any ADENT.MD file ?", "Have we got an AGENTS.md?",
                     "Do we have agent.md?", "Any README files?", "Are there instructions?"):
            self.assertEqual(classify_development_request(text), "inspection", text)
