from pathlib import Path
import logging
import tempfile
import time
import unittest

from genie_assistant.actions import ActionRouter
from genie_assistant.conversation import ContextManager, ResponseGenerator, ResponseRouter, TurnOrchestrator
from genie_assistant.llm import LLMProvider, LLMRequest, LLMResponse
from genie_assistant.memory import MemorySearchEngine, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.memory_service import AssistantMemoryService
from genie_assistant.services.task_queue_service import AssistantTaskQueueService
from genie_assistant.services.text_chat_service import TextChatService


class _StubProvider(LLMProvider):
    provider_name = "stub"

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        del request
        return LLMResponse(
            text="Queued reply from the local provider.",
            provider_name="stub-local",
            model_name="local-model",
            confidence_score=0.8,
            metadata={},
        )


class TaskQueueServiceTests(unittest.TestCase):
    def test_worker_processes_pending_task_and_links_session_turns(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            text_chat_service = _build_text_chat_service(repository)
            service = AssistantTaskQueueService(
                repository=repository,
                text_chat_service=text_chat_service,
                logger=logging.getLogger("genie_assistant.tests.task_queue"),
                can_process=lambda: True,
                poll_interval_seconds=0.05,
                heartbeat_interval_seconds=0.05,
                id_factory=lambda: "task-001",
            )

            submission = service.submit_task(
                title="Queued implementation task",
                instructions_text="Explain the Asia session bias.",
                language_preference="English",
                task_type="structured_prompt",
            )
            service.start()
            completed = _wait_for_task_status(repository, submission.task.id, "completed")
            service.stop()

            session = repository.get_session(completed.session_id)
            turns = repository.get_session_turns(completed.session_id)

        self.assertEqual(completed.status, "completed")
        self.assertIsNotNone(session)
        assert session is not None
        self.assertEqual(session.title, "Queued implementation task")
        self.assertEqual(session.metadata["conversation_mode"], "task_queue")
        self.assertEqual(session.metadata["task_id"], "task-001")
        self.assertEqual(session.metadata["task_type"], "structured_prompt")
        self.assertEqual(len(turns), 2)
        self.assertEqual(turns[0].source_type, "task_queue")
        self.assertEqual(turns[1].speaker, "assistant")
        self.assertTrue(completed.result_summary)

    def test_cancel_task_rejects_non_pending_items(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            text_chat_service = _build_text_chat_service(repository)
            service = AssistantTaskQueueService(
                repository=repository,
                text_chat_service=text_chat_service,
                logger=logging.getLogger("genie_assistant.tests.task_queue"),
                can_process=lambda: True,
                id_factory=lambda: "task-002",
            )

            task = service.submit_task(
                title="Pending task",
                instructions_text="Queue this request.",
                language_preference="Auto",
            ).task
            cancelled = service.cancel_task(task.id)

            self.assertEqual(cancelled.status, "cancelled")
            with self.assertRaisesRegex(ValueError, "Only saved or pending tasks"):
                service.cancel_task(task.id)

    def test_saved_tasks_wait_for_assignment_and_run_in_order(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            database_path = Path(tmp_dir) / "genie_assistant.db"
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database_path))
            identifiers = iter(("task-first", "task-second"))
            service = AssistantTaskQueueService(
                repository=repository,
                text_chat_service=_build_text_chat_service(repository),
                logger=logging.getLogger("genie_assistant.tests.task_queue"),
                can_process=lambda: True,
                poll_interval_seconds=0.05,
                id_factory=lambda: next(identifiers),
            )
            first = service.submit_task(
                title="First", instructions_text="First instruction",
                language_preference="English", start_immediately=False,
            ).task
            second = service.submit_task(
                title="Second", instructions_text="Second instruction",
                language_preference="English", start_immediately=False,
            ).task
            service.start()
            try:
                time.sleep(0.15)
                self.assertEqual(repository.get_task(first.id).status, "draft")
                self.assertEqual(repository.get_task(second.id).status, "draft")
                self.assertEqual(service.run_all_saved_tasks(), 2)
                self.assertEqual(service.run_all_saved_tasks(), 0)
                first_done = _wait_for_task_status(repository, first.id, "completed")
                second_done = _wait_for_task_status(repository, second.id, "completed")
                self.assertLessEqual(first_done.completed_at, second_done.started_at)
                with self.assertRaisesRegex(ValueError, "Only saved tasks"):
                    service.run_task(first.id)
            finally:
                service.stop()

            reopened = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database_path))
            self.assertEqual(reopened.get_task(first.id).status, "completed")
            self.assertEqual(reopened.get_task(second.id).status, "completed")

    def test_one_saved_task_can_run_while_another_stays_saved(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            identifiers = iter(("first", "second"))
            service = AssistantTaskQueueService(
                repository=repository,
                text_chat_service=_build_text_chat_service(repository),
                logger=logging.getLogger("genie_assistant.tests.task_queue"),
                can_process=lambda: True,
                id_factory=lambda: next(identifiers),
            )
            for title in ("First", "Second"):
                service.submit_task(
                    title=title, instructions_text=title,
                    language_preference="Auto", start_immediately=False,
                )
            self.assertEqual(service.run_task("first").status, "pending")
            self.assertEqual(repository.get_task("second").status, "draft")
            self.assertEqual(service.cancel_task("second").status, "cancelled")

    def test_edit_saved_task_persists_and_cannot_change_queued_task(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            database_path = Path(tmp_dir) / "genie_assistant.db"
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database_path))
            service = AssistantTaskQueueService(
                repository=repository,
                text_chat_service=_build_text_chat_service(repository),
                logger=logging.getLogger("genie_assistant.tests.task_queue"),
                can_process=lambda: False,
                id_factory=lambda: "editable-task",
            )
            original = service.submit_task(
                title="Original", instructions_text="Next action:\nReview",
                language_preference="English", task_type="conversation_followup",
                metadata={"source_session_id": "session-1"}, start_immediately=False,
            ).task
            updated = service.edit_task(
                original.id, title="Updated", instructions_text=(
                    "Next action:\nVerify results\n\nConversation context:\nEarlier discussion"
                ),
            )
            reopened = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database_path))
            stored = reopened.get_task(original.id)
            self.assertEqual(updated.status, "draft")
            self.assertEqual(stored.title, "Updated")
            self.assertIn("Earlier discussion", stored.instructions_text)
            self.assertEqual(stored.metadata, original.metadata)
            self.assertEqual(stored.task_type, original.task_type)
            self.assertEqual(stored.created_at, original.created_at)
            with self.assertRaisesRegex(ValueError, "next action"):
                service.edit_task(original.id, title="Updated", instructions_text="  ")
            service.run_task(original.id)
            with self.assertRaisesRegex(ValueError, "Only saved tasks"):
                service.edit_task(original.id, title="Too late", instructions_text="Changed")
            self.assertEqual(reopened.get_task(original.id).title, "Updated")


def _build_text_chat_service(repository: SQLiteAssistantStore) -> TextChatService:
    memory_service = AssistantMemoryService(repository)
    return TextChatService(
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


def _wait_for_task_status(
    repository: SQLiteAssistantStore,
    task_id: str,
    expected_status: str,
    *,
    timeout_seconds: float = 5.0,
):
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        task = repository.get_task(task_id)
        if task is not None and task.status == expected_status:
            return task
        time.sleep(0.05)
    raise AssertionError(f"Task {task_id} did not reach status {expected_status!r} within {timeout_seconds} seconds.")


if __name__ == "__main__":
    unittest.main()
