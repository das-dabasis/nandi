from datetime import UTC, datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from genie_assistant.actions import ActionRouter
from genie_assistant.conversation import ContextManager, ResponseGenerator, ResponseRouter, TurnOrchestrator
from genie_assistant.evolution import EvolutionResult
from genie_assistant.development.coordinator import DevelopmentCoordinator
from genie_assistant.development.store import DevelopmentStore
from genie_assistant.development.tasks import DevelopmentTasks
from genie_assistant.development.task_conversation import DevelopmentTaskConversation
from genie_assistant.llm import LLMProvider, LLMRequest, LLMResponse
from genie_assistant.memory import MemorySearchEngine, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.memory_service import AssistantMemoryService
from genie_assistant.services.text_chat_service import TextChatService


class _StubProvider(LLMProvider):
    provider_name = "stub"

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        del request
        return LLMResponse(
            text="Local reasoning answer.",
            provider_name="stub-local",
            model_name="local-model",
            confidence_score=0.7,
            metadata={},
        )


class _NoAnswerProvider(LLMProvider):
    provider_name = "none"

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        del request
        return None


class GenieAssistantConversationFlowTests(unittest.TestCase):
    def test_atlas_business_answer_is_grounded_in_report_service_and_saved_to_history(self):
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "assistant.db"))
            memory_service = AssistantMemoryService(repository)
            control = Mock()
            control.respond.return_value = "Atlas business report: manually verified receipts USD 20.00. Profit is not measurable."
            orchestrator = TurnOrchestrator(memory_service=memory_service, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service), business_control=control,
                response_router=ResponseRouter(generator=ResponseGenerator(), local_provider=_StubProvider(),
                    cloud_provider=None, action_router=ActionRouter(actions=())))
            service = TextChatService(memory_service=memory_service, orchestrator=orchestrator)
            result = service.send_message(text="Show Atlas business report", language_preference="English")
            self.assertEqual(result.response_source, "tool_action")
            self.assertEqual(result.answer_text, control.respond.return_value)
            self.assertEqual(memory_service.get_session_turns(result.session_id)[-1].text, result.answer_text)

    def test_chat_task_answer_uses_current_development_store(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            database = Path(tmp_dir) / "assistant.db"
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database))
            memory_service = AssistantMemoryService(repository)
            tasks = DevelopmentTasks(database)
            task_id = tasks.create(goal="Check dates", project_id="genie")
            orchestrator = TurnOrchestrator(
                memory_service=memory_service, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(), local_provider=_NoAnswerProvider(),
                    cloud_provider=None, action_router=ActionRouter(actions=()),
                ),
                development_tasks=DevelopmentTaskConversation(tasks),
            )
            service = TextChatService(memory_service=memory_service, orchestrator=orchestrator)
            first = service.send_message(text="development task queue", language_preference="English")
            self.assertEqual(first.response_source, "development_tasks")
            self.assertIn("Check dates | idea", first.answer_text)
            tasks.transition(task_id, "approve")
            second = service.send_message(text=f"development task {task_id}",
                                          language_preference="English", session_id=first.session_id)
            self.assertIn("status: approved", second.answer_text)
            development = service.send_message(text="development task queue", language_preference="English",
                                               development_mode=True, project_id="genie")
            self.assertEqual(development.response_source, "development_tasks")
            self.assertIn("Check dates | approved", development.answer_text)

    def test_development_chat_accepts_large_pasted_log(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            genie = root / "genie"
            genie.mkdir()
            database = root / "assistant.db"
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database))
            memory_service = AssistantMemoryService(repository)
            orchestrator = TurnOrchestrator(
                memory_service=memory_service, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(), local_provider=_StubProvider(),
                    cloud_provider=None, action_router=ActionRouter(actions=()),
                ),
                development_coordinator=DevelopmentCoordinator(DevelopmentStore(database, genie), object()),
            )
            service = TextChatService(memory_service=memory_service, orchestrator=orchestrator)
            message = "What happened in this log? " + " ".join(f"event{index}" for index in range(1400))
            with patch("genie_assistant.development.coordinator.run_codex", return_value="Inspection completed"):
                result = service.send_message(
                    text=message, language_preference="English",
                    development_mode=True, project_id="genie",
                )
            self.assertEqual(result.response_source, "development_inspection")
            self.assertEqual(result.assistant_turn.text, "Inspection completed")

    def test_development_inspection_persists_and_followup_keeps_interface_context(self):
        class RecordingProvider(_StubProvider):
            def __init__(self):
                self.requests = []

            def generate(self, request):
                self.requests.append(request)
                return super().generate(request)

        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            genie = root / "genie"
            genie.mkdir()
            database = root / "assistant.db"
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database))
            memory_service = AssistantMemoryService(repository)
            store = DevelopmentStore(database, genie)
            provider = RecordingProvider()
            orchestrator = TurnOrchestrator(
                memory_service=memory_service, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(), local_provider=provider,
                    cloud_provider=None, action_router=ActionRouter(actions=()),
                ),
                development_coordinator=DevelopmentCoordinator(store, object()),
            )
            service = TextChatService(memory_service=memory_service, orchestrator=orchestrator)
            with patch("genie_assistant.development.coordinator.run_codex", return_value="Inspected app.py"):
                first = service.send_message(
                    text="Inspect your code", language_preference="English",
                    development_mode=True, project_id="genie",
                )
            self.assertEqual(first.response_source, "development_inspection")
            self.assertEqual(first.assistant_turn.text, "Inspected app.py")
            with patch("genie_assistant.development.coordinator.run_codex", return_value="No change was recorded") as runner:
                second = service.send_message(
                    text="Did you change yourself?", language_preference="English",
                    session_id=first.session_id, development_mode=True, project_id="genie",
                )
            self.assertEqual(second.response_source, "development_inspection")
            self.assertEqual(runner.call_args.kwargs["cwd"], genie)
            self.assertIn("Inspected app.py", runner.call_args.args[0])
            self.assertEqual(provider.requests, [])
            history = service.send_message(
                text="Can you go previous history?", language_preference="English",
                development_mode=True, project_id="genie",
            )
            self.assertEqual(history.response_source, "development_history")
            self.assertIn("Inspect your code", history.assistant_turn.text)

    def test_development_chat_routes_explicit_requests_and_keeps_context(self):
        class RecordingEvolutionEngine:
            def __init__(self):
                self.requests = []

            def run(self, request, *, explicit=False, prior_turns=()):
                self.requests.append((request, explicit, tuple(turn.text for turn in prior_turns)))
                return EvolutionResult(False, "Mocked development result")

        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            evolution = RecordingEvolutionEngine()
            orchestrator = TurnOrchestrator(
                memory_service=memory_service, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(), local_provider=_StubProvider(),
                    cloud_provider=None, action_router=ActionRouter(actions=()),
                ),
                evolution_engine=evolution,
            )
            service = TextChatService(memory_service=memory_service, orchestrator=orchestrator)
            first = service.send_message(
                text="Align the header", language_preference="English",
                development_mode=True,
            )
            second = service.send_message(
                text="Use a smaller label", language_preference="English",
                session_id=first.session_id, development_mode=True,
            )
            normal = service.send_message(text="How are you?", language_preference="English")
            self.assertEqual(repository.get_session(first.session_id).metadata["conversation_mode"], "development")
            self.assertEqual(repository.get_session(first.session_id).title, "Align the header")
        self.assertEqual(first.response_source, "evolution")
        self.assertEqual(second.session_id, first.session_id)
        self.assertEqual(normal.response_source, "local_llm")
        self.assertEqual(evolution.requests[0], ("Align the header", True, ()))
        self.assertEqual(evolution.requests[1][2], ("Align the header", "Mocked development result"))

    def test_typed_edit_followup_reaches_evolution_runner(self):
        class RecordingEvolutionEngine:
            def __init__(self):
                self.requests = []

            def run(self, request):
                self.requests.append(request)
                return EvolutionResult(False, "Mocked development result")

        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            session = memory_service.start_session("GUI request", metadata={})
            prior_request = "Can you make the gui full screen so it can fit the window size?"
            memory_service.add_turn(
                session_id=session.id, speaker="user", text=prior_request,
                language="en", turn_index=1, source_type="text", metadata={},
            )
            memory_service.add_turn(
                session_id=session.id, speaker="assistant", text="That needs a layout change.",
                language="en", turn_index=2, source_type="local_llm", metadata={},
            )
            evolution = RecordingEvolutionEngine()
            orchestrator = TurnOrchestrator(
                memory_service=memory_service, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(), local_provider=_NoAnswerProvider(),
                    cloud_provider=None, action_router=ActionRouter(actions=()),
                ),
                evolution_engine=evolution,
            )
            result = TextChatService(
                memory_service=memory_service, orchestrator=orchestrator,
            ).send_message(
                text="Please change the code", language_preference="English", session_id=session.id,
            )
        self.assertEqual(result.response_source, "evolution")
        self.assertEqual(evolution.requests, [prior_request])

    def test_explicit_personal_fact_persists_across_sessions(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            earlier = memory_service.start_session("Earlier conversation", metadata={})
            orchestrator = TurnOrchestrator(
                memory_service=memory_service, memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(), local_provider=_NoAnswerProvider(),
                    cloud_provider=None, action_router=ActionRouter(actions=()),
                ),
            )
            remembered = orchestrator.process_user_turn(
                session_id=earlier.id,
                user_text="Nandi, remember that my preferred name is Swayam.", language="en",
            )
            current = memory_service.start_session("Current conversation", metadata={})
            hits = MemorySearchEngine(repository).search("What is my preferred name?")
            broad_recall = MemorySearchEngine(repository).search("What do you remember about me?")
            context = ContextManager(memory_service).build(current.id, hits)
            personal = [item for item in hits if item.metadata.get("domain") == "personal"]
        self.assertEqual(remembered.answer_text, "I'll remember that.")
        self.assertTrue(personal)
        self.assertIn("Swayam", personal[0].content)
        self.assertTrue(any(item.metadata.get("domain") == "personal" for item in broad_recall))
        self.assertIn("Earlier conversations", context.recent_turns_text)
        self.assertIn("preferred name is Swayam", context.recent_turns_text)
        self.assertNotIn("I'll remember that", context.recent_turns_text)

    def test_active_chat_context_keeps_both_sides_and_excludes_other_sessions(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            unrelated = memory_service.start_session("Task result", metadata={"conversation_mode": "task_queue"})
            memory_service.add_turn(session_id=unrelated.id, speaker="user", text="Unrelated task",
                                    language="en", turn_index=1, source_type="task_queue", metadata={})
            current = memory_service.start_session("Main chat", metadata={"conversation_mode": "text"})
            for index in range(1, 19):
                memory_service.add_turn(
                    session_id=current.id, speaker="user" if index % 2 else "assistant",
                    text=f"Turn {index}", language="en", turn_index=index,
                    source_type="text", metadata={},
                )
            context = ContextManager(memory_service).build(current.id, ())
        self.assertIn("user: Turn 3", context.recent_turns_text)
        self.assertIn("assistant: Turn 18", context.recent_turns_text)
        self.assertNotIn("Turn 1\n", context.recent_turns_text)
        self.assertNotIn("Unrelated task", context.recent_turns_text)

    def test_orchestrator_persists_user_assistant_and_response_event(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            timestamps = iter(
                (
                    datetime(2026, 3, 14, 23, 0, tzinfo=UTC),
                    datetime(2026, 3, 14, 23, 1, tzinfo=UTC),
                    datetime(2026, 3, 14, 23, 2, tzinfo=UTC),
                    datetime(2026, 3, 14, 23, 3, tzinfo=UTC),
                )
            )
            memory_service = AssistantMemoryService(repository, clock=lambda: next(timestamps))
            session = memory_service.start_session("New conversation", metadata={})
            orchestrator = TurnOrchestrator(
                memory_service=memory_service,
                memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(),
                    local_provider=_StubProvider(),
                    cloud_provider=None,
                    action_router=ActionRouter(actions=()),
                ),
            )

            result = orchestrator.process_user_turn(
                session_id=session.id,
                user_text="Explain the session open setup.",
                language="en",
            )
            turns = repository.get_session_turns(session.id)
            response_events = repository.recent_response_events(session_id=session.id, limit=10)
            knowledge = repository.search_knowledge_memory("session open", limit=10)

        self.assertEqual(result.response_source, "local_llm")
        self.assertEqual(len(turns), 2)
        self.assertEqual(turns[0].speaker, "user")
        self.assertEqual(turns[1].speaker, "assistant")
        self.assertEqual(turns[1].metadata["model_used"], "local-model")
        self.assertEqual(len(response_events), 1)
        self.assertEqual(response_events[0].local_model_used, "local-model")
        self.assertTrue(knowledge)

    def test_generator_only_fallback_does_not_promote_knowledge_memory(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            session = memory_service.start_session("New conversation", metadata={})
            orchestrator = TurnOrchestrator(
                memory_service=memory_service,
                memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(),
                    local_provider=_NoAnswerProvider(),
                    cloud_provider=None,
                    action_router=ActionRouter(actions=()),
                ),
            )

            result = orchestrator.process_user_turn(
                session_id=session.id,
                user_text="What do you know?",
                language="en",
            )
            knowledge = repository.search_knowledge_memory("what do you know", limit=10)

        self.assertEqual(result.response_source, "hybrid")
        self.assertFalse(knowledge)


if __name__ == "__main__":
    unittest.main()
