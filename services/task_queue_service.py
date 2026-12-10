"""Background worker for queued assistant tasks."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import threading
from typing import Callable
from uuid import uuid4

from ..memory import AssistantRepository, AssistantTaskDraft, AssistantTaskRecord
from ..stt import normalize_language_choice
from .text_chat_service import TextChatService


@dataclass(frozen=True, slots=True)
class AssistantTaskSubmission:
    """Queued-task creation result."""

    task: AssistantTaskRecord


class AssistantTaskQueueService:
    """Process pending assistant tasks sequentially through the typed-chat flow."""

    def __init__(
        self,
        *,
        repository: AssistantRepository,
        text_chat_service: TextChatService,
        logger: logging.Logger,
        can_process: Callable[[], bool],
        poll_interval_seconds: float = 0.75,
        heartbeat_interval_seconds: float = 5.0,
        id_factory: Callable[[], str] | None = None,
    ) -> None:
        self._repository = repository
        self._text_chat_service = text_chat_service
        self._logger = logger
        self._can_process = can_process
        self._poll_interval_seconds = max(0.05, float(poll_interval_seconds))
        self._heartbeat_interval_seconds = max(0.25, float(heartbeat_interval_seconds))
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._processing_task_id: str | None = None
        self._state_lock = threading.Lock()

    @property
    def is_processing(self) -> bool:
        with self._state_lock:
            return self._processing_task_id is not None

    def start(self) -> None:
        with self._state_lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._stop_event = threading.Event()
            requeued = self._repository.requeue_running_tasks()
            if requeued:
                self._logger.warning("Requeued %s interrupted running task(s).", requeued)
            self._worker = threading.Thread(
                target=self._run_loop,
                name="genie-assistant-task-queue",
                daemon=True,
            )
            self._worker.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._state_lock:
            worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=max(1.0, self._poll_interval_seconds * 4))
        with self._state_lock:
            self._worker = None
            self._processing_task_id = None

    def submit_task(
        self,
        *,
        title: str,
        instructions_text: str,
        language_preference: str | None,
        task_type: str = "structured_prompt",
        metadata: dict[str, object] | None = None,
        start_immediately: bool = True,
    ) -> AssistantTaskSubmission:
        task_id = self._id_factory()
        draft = AssistantTaskDraft(
            title=_normalized_task_title(title, instructions_text),
            instructions_text=instructions_text.strip(),
            preferred_language=normalize_language_choice(language_preference) or "auto",
            task_type=task_type.strip() or "structured_prompt",
            metadata=dict(metadata or {}),
        )
        task = self._repository.create_task(
            task_id, draft, status="pending" if start_immediately else "draft",
        )
        self._logger.info("Saved assistant task id=%s status=%s title=%s", task.id, task.status, task.title)
        return AssistantTaskSubmission(task=task)

    def run_task(self, task_id: str) -> AssistantTaskRecord:
        task = self._repository.queue_draft_task(task_id)
        if task is not None:
            return task
        existing = self._repository.get_task(task_id)
        if existing is None:
            raise ValueError(f"Task was not found: {task_id}")
        raise ValueError(f"Only saved tasks can be run. Current status: {existing.status}")

    def get_task(self, task_id: str) -> AssistantTaskRecord | None:
        return self._repository.get_task(task_id)

    def edit_task(self, task_id: str, *, title: str, instructions_text: str) -> AssistantTaskRecord:
        if not title.strip() or not instructions_text.strip():
            raise ValueError("Task title and next action must not be empty.")
        task = self._repository.update_draft_task(
            task_id, title=title, instructions_text=instructions_text,
        )
        if task is not None:
            return task
        existing = self._repository.get_task(task_id)
        if existing is None:
            raise ValueError(f"Task was not found: {task_id}")
        raise ValueError(f"Only saved tasks can be edited. Current status: {existing.status}")

    def run_all_saved_tasks(self) -> int:
        return self._repository.queue_all_draft_tasks()

    def cancel_task(self, task_id: str) -> AssistantTaskRecord:
        task = self._repository.cancel_task(task_id)
        if task is not None:
            return task
        existing = self._repository.get_task(task_id)
        if existing is None:
            raise ValueError(f"Queued task was not found: {task_id}")
        raise ValueError(f"Only saved or pending tasks can be cancelled. Current status: {existing.status}")

    def archive_task(self, task_id: str) -> AssistantTaskRecord:
        task = self._repository.archive_task(task_id)
        if task is not None:
            return task
        raise ValueError("Task cannot be archived while running, or is already archived or missing.")

    def restore_task(self, task_id: str) -> AssistantTaskRecord:
        task = self._repository.restore_task(task_id)
        if task is not None:
            return task
        raise ValueError("Task is not archived or was not found.")

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            if not self._can_process():
                self._stop_event.wait(self._poll_interval_seconds)
                continue

            task = self._repository.claim_next_pending_task()
            if task is None:
                self._stop_event.wait(self._poll_interval_seconds)
                continue
            self._process_task(task)

    def _process_task(self, task: AssistantTaskRecord) -> None:
        with self._state_lock:
            self._processing_task_id = task.id

        heartbeat_stop = threading.Event()
        heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            args=(task.id, heartbeat_stop),
            name=f"genie-assistant-task-heartbeat-{task.id}",
            daemon=True,
        )
        heartbeat_thread.start()
        self._logger.info("Processing queued task id=%s type=%s", task.id, task.task_type)

        try:
            result = self._text_chat_service.send_message(
                text=task.instructions_text,
                language_preference=task.preferred_language,
                session_title=task.title,
                session_metadata=_build_task_session_metadata(task),
                user_source_type="task_queue",
            )
            completed = self._repository.complete_task(
                task.id,
                session_id=result.session_id,
                user_turn_id=result.user_turn.id,
                assistant_turn_id=result.assistant_turn.id,
                result_summary=_summarize_result(result.answer_text),
            )
            self._logger.info("Completed queued task id=%s session_id=%s", completed.id, completed.session_id)
        except Exception as exc:
            self._repository.fail_task(task.id, error_message=str(exc))
            self._logger.exception("Queued task failed id=%s", task.id)
        finally:
            heartbeat_stop.set()
            heartbeat_thread.join(timeout=max(0.1, self._heartbeat_interval_seconds))
            with self._state_lock:
                self._processing_task_id = None

    def _heartbeat_loop(self, task_id: str, stop_event: threading.Event) -> None:
        while not stop_event.wait(self._heartbeat_interval_seconds):
            try:
                if self._repository.touch_task(task_id) is None:
                    return
            except Exception:
                self._logger.exception("Queued task heartbeat failed for id=%s", task_id)
                return


def _build_task_session_metadata(task: AssistantTaskRecord) -> dict[str, object]:
    metadata = dict(task.metadata)
    metadata["conversation_mode"] = "task_queue"
    metadata["task_id"] = task.id
    metadata["task_type"] = task.task_type
    return metadata


def _normalized_task_title(title: str, instructions_text: str) -> str:
    cleaned_title = title.strip()
    if cleaned_title:
        return cleaned_title
    compact = " ".join(part.strip() for part in instructions_text.splitlines() if part.strip())
    if not compact:
        return "Queued task"
    if len(compact) <= 72:
        return compact
    return compact[:69].rstrip() + "..."


def _summarize_result(answer_text: str, limit: int = 240) -> str:
    compact = " ".join(part.strip() for part in answer_text.splitlines() if part.strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."
