from pathlib import Path
import tempfile
import unittest

from genie_assistant.actions import ActionRouter
from genie_assistant.conversation import ContextManager, ResponseGenerator, ResponseRouter, TurnOrchestrator
from genie_assistant.llm import LLMProvider, LLMRequest, LLMResponse
from genie_assistant.memory import MemorySearchEngine, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.memory_service import AssistantMemoryService
from genie_assistant.services.text_chat_service import TextChatService


class _StubProvider(LLMProvider):
    provider_name = "stub"

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        del request
        return LLMResponse(
            text="Typed reply from the local provider.",
            provider_name="stub-local",
            model_name="local-model",
            confidence_score=0.8,
            metadata={},
        )


class TextChatServiceTests(unittest.TestCase):
    def test_send_message_creates_text_session_and_persists_text_source_type(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            service = TextChatService(
                memory_service=memory_service,
                orchestrator=TurnOrchestrator(
                    memory_service=memory_service,
                    memory_search=MemorySearchEngine(repository),
                    context_manager=ContextManager(memory_service),
                    response_router=ResponseRouter(
                        generator=ResponseGenerator(),
                        local_provider=_StubProvider(),
                        cloud_provider=None,
                        action_router=ActionRouter(actions=()),
                    ),
                ),
            )

            result = service.send_message(
                text="Explain the Asia session bias.",
                language_preference="English",
            )
            session = repository.get_session(result.session_id)
            turns = repository.get_session_turns(result.session_id)
            empty_session = memory_service.start_session("New conversation", {"conversation_mode": "voice"})
            memory_service.update_session_title(
                empty_session.id, "Faizabad conversation", preserve_title=True,
            )
            service.send_message(
                text="Continue this topic", language_preference="English",
                session_id=empty_session.id,
            )
            renamed_session = repository.get_session(empty_session.id)

        self.assertTrue(result.created_new_session)
        self.assertIsNotNone(session)
        assert session is not None
        self.assertEqual(session.metadata["conversation_mode"], "text")
        self.assertEqual(session.metadata["language_preference"], "en")
        self.assertEqual(len(turns), 2)
        self.assertEqual(turns[0].speaker, "user")
        self.assertEqual(turns[0].source_type, "text")
        self.assertEqual(turns[0].language, "en")
        self.assertEqual(turns[1].speaker, "assistant")
        self.assertNotEqual(session.title, "Typed chat")
        self.assertEqual(renamed_session.title, "Faizabad conversation")

    def test_send_message_reuses_session_and_detects_bengali_for_auto_language(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            service = TextChatService(
                memory_service=memory_service,
                orchestrator=TurnOrchestrator(
                    memory_service=memory_service,
                    memory_search=MemorySearchEngine(repository),
                    context_manager=ContextManager(memory_service),
                    response_router=ResponseRouter(
                        generator=ResponseGenerator(),
                        local_provider=_StubProvider(),
                        cloud_provider=None,
                        action_router=ActionRouter(actions=()),
                    ),
                ),
            )

            first_result = service.send_message(
                text="প্রথম প্রশ্ন",
                language_preference="Auto",
            )
            second_result = service.send_message(
                text="Follow up",
                language_preference="English",
                session_id=first_result.session_id,
            )
            turns = repository.get_session_turns(first_result.session_id)

        self.assertTrue(first_result.created_new_session)
        self.assertFalse(second_result.created_new_session)
        self.assertEqual(first_result.session_id, second_result.session_id)
        self.assertEqual(len(turns), 4)
        self.assertEqual(turns[0].language, "bn")
        self.assertEqual(turns[0].source_type, "text")
        self.assertEqual(turns[2].language, "en")

    def test_send_message_supports_custom_task_session_metadata(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            service = TextChatService(
                memory_service=memory_service,
                orchestrator=TurnOrchestrator(
                    memory_service=memory_service,
                    memory_search=MemorySearchEngine(repository),
                    context_manager=ContextManager(memory_service),
                    response_router=ResponseRouter(
                        generator=ResponseGenerator(),
                        local_provider=_StubProvider(),
                        cloud_provider=None,
                        action_router=ActionRouter(actions=()),
                    ),
                ),
            )

            result = service.send_message(
                text="Execute the queued implementation task.",
                language_preference="English",
                session_title="Queued implementation task",
                session_metadata={
                    "conversation_mode": "task_queue",
                    "task_id": "task-001",
                    "task_type": "structured_prompt",
                },
                user_source_type="task_queue",
            )
            session = repository.get_session(result.session_id)
            turns = repository.get_session_turns(result.session_id)

        self.assertIsNotNone(session)
        assert session is not None
        self.assertEqual(session.title, "Queued implementation task")
        self.assertEqual(session.metadata["conversation_mode"], "task_queue")
        self.assertEqual(session.metadata["task_id"], "task-001")
        self.assertEqual(turns[0].source_type, "task_queue")


if __name__ == "__main__":
    unittest.main()
