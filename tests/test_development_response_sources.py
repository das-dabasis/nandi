"""Development routes must persist through the shared response event schema."""

from pathlib import Path
import tempfile
import threading
import unittest

from genie_assistant.actions import ActionRouter
from genie_assistant.conversation import ContextManager, ResponseGenerator, ResponseRouter, TurnOrchestrator
from genie_assistant.development.coordinator import DevelopmentCoordinator
from genie_assistant.development.store import DevelopmentStore
from genie_assistant.memory import MemorySearchEngine, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.memory_service import AssistantMemoryService
from genie_assistant.services.text_chat_service import TextChatService


class DevelopmentResponseSourceTests(unittest.TestCase):
    def test_status_and_cancelled_responses_are_persisted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie_root = root / "genie"
            genie_root.mkdir()
            database = root / "assistant.db"
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database))
            memory_service = AssistantMemoryService(repository)
            orchestrator = TurnOrchestrator(
                memory_service=memory_service,
                memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(), local_provider=None,
                    cloud_provider=None, action_router=ActionRouter(actions=()),
                ),
                development_coordinator=DevelopmentCoordinator(
                    DevelopmentStore(database, genie_root), object(),
                ),
            )
            service = TextChatService(memory_service=memory_service, orchestrator=orchestrator)

            status = service.send_message(
                text="where are we?", language_preference="English", development_mode=True,
            )
            self.assertEqual(status.response_source, "development_status")
            self.assertEqual(status.assistant_turn.source_type, "development_status")

            cancelled = threading.Event()
            cancelled.set()
            stopped = service.send_message(
                text="where are we?", language_preference="English", development_mode=True,
                session_id=status.session_id, cancel_event=cancelled,
            )
            self.assertEqual(stopped.response_source, "development_cancelled")
            self.assertEqual(stopped.assistant_turn.text, "Development run stopped.")
            self.assertEqual(stopped.assistant_turn.source_type, "development_cancelled")

            events = repository.recent_response_events(session_id=status.session_id, limit=10)
            self.assertEqual({event.response_source for event in events},
                             {"development_status", "development_cancelled"})
            self.assertEqual(len(events), 2)


if __name__ == "__main__":
    unittest.main()
