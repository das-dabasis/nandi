"""Repository interface for assistant storage."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Sequence

from .schema import (
    AssistantTaskDraft,
    AssistantTaskRecord,
    ConversationSessionDraft,
    ConversationSessionRecord,
    ConversationTurnDraft,
    ConversationTurnRecord,
    KnowledgeMemoryDraft,
    KnowledgeMemoryRecord,
    ResponseEventDraft,
    ResponseEventRecord,
    ToolEventDraft,
    ToolEventRecord,
)


class AssistantRepository(ABC):
    """Persistence boundary for the assistant."""

    @abstractmethod
    def create_task(self, task_id: str, draft: AssistantTaskDraft, *, status: str = "pending") -> AssistantTaskRecord:
        """Create one saved or queued assistant task."""

    @abstractmethod
    def update_draft_task(self, task_id: str, *, title: str, instructions_text: str) -> AssistantTaskRecord | None:
        """Update a saved draft, returning None if it is no longer a draft."""

    @abstractmethod
    def queue_draft_task(self, task_id: str) -> AssistantTaskRecord | None:
        """Queue one draft task, returning None if it is no longer a draft."""

    @abstractmethod
    def queue_all_draft_tasks(self) -> int:
        """Queue all draft tasks for sequential execution."""

    @abstractmethod
    def get_task(self, task_id: str) -> AssistantTaskRecord | None:
        """Return one queued task."""

    @abstractmethod
    def recent_tasks(
        self,
        *,
        limit: int = 20,
        status: str | None = None,
        archived: bool | None = False,
    ) -> Sequence[AssistantTaskRecord]:
        """Return recent tasks, optionally filtered by status."""

    @abstractmethod
    def claim_next_pending_task(self) -> AssistantTaskRecord | None:
        """Atomically claim the next pending task for execution."""

    @abstractmethod
    def touch_task(self, task_id: str) -> AssistantTaskRecord | None:
        """Update the task heartbeat while it is running."""

    @abstractmethod
    def complete_task(
        self,
        task_id: str,
        *,
        session_id: str,
        user_turn_id: str,
        assistant_turn_id: str,
        result_summary: str,
    ) -> AssistantTaskRecord:
        """Mark a running task as completed."""

    @abstractmethod
    def fail_task(
        self,
        task_id: str,
        *,
        error_message: str,
    ) -> AssistantTaskRecord:
        """Mark a running task as failed."""

    @abstractmethod
    def cancel_task(self, task_id: str) -> AssistantTaskRecord | None:
        """Cancel a pending task."""

    @abstractmethod
    def archive_task(self, task_id: str) -> AssistantTaskRecord | None:
        """Archive a task unless it is running."""

    @abstractmethod
    def restore_task(self, task_id: str) -> AssistantTaskRecord | None:
        """Restore an archived task to the active list."""

    @abstractmethod
    def requeue_running_tasks(self) -> int:
        """Return interrupted running tasks back to the pending queue."""

    @abstractmethod
    def create_session(self, session_id: str, draft: ConversationSessionDraft) -> ConversationSessionRecord:
        """Create one conversation session."""

    @abstractmethod
    def end_session(self, session_id: str) -> None:
        """Mark a session as ended."""

    @abstractmethod
    def update_session_title(self, session_id: str, title: str, *, preserve_title: bool = False) -> None:
        """Update a session title."""

    @abstractmethod
    def add_turn(self, turn_id: str, draft: ConversationTurnDraft) -> ConversationTurnRecord:
        """Persist one conversation turn."""

    @abstractmethod
    def add_knowledge_memory(self, memory_id: str, draft: KnowledgeMemoryDraft) -> KnowledgeMemoryRecord:
        """Persist one knowledge memory entry."""

    @abstractmethod
    def add_response_event(self, event_id: str, draft: ResponseEventDraft) -> ResponseEventRecord:
        """Persist one routing response event."""

    @abstractmethod
    def add_tool_event(self, event_id: str, draft: ToolEventDraft) -> ToolEventRecord:
        """Persist one tool execution event."""

    @abstractmethod
    def recent_sessions(self, limit: int = 20) -> Sequence[ConversationSessionRecord]:
        """Return recent sessions."""

    @abstractmethod
    def get_session(self, session_id: str) -> ConversationSessionRecord | None:
        """Return one session."""

    @abstractmethod
    def get_session_turns(self, session_id: str) -> Sequence[ConversationTurnRecord]:
        """Return all turns for one session."""

    @abstractmethod
    def search_turns(
        self,
        text: str,
        *,
        language: str | None = None,
        speaker: str | None = None,
        limit: int = 20,
    ) -> Sequence[ConversationTurnRecord]:
        """Search stored turns."""

    @abstractmethod
    def search_knowledge_memory(
        self,
        text: str,
        *,
        limit: int = 20,
    ) -> Sequence[KnowledgeMemoryRecord]:
        """Search knowledge memory."""

    @abstractmethod
    def recent_response_events(
        self,
        *,
        session_id: str | None = None,
        limit: int = 20,
    ) -> Sequence[ResponseEventRecord]:
        """Return recent routing events."""

    @abstractmethod
    def recent_tool_events(
        self,
        *,
        session_id: str | None = None,
        limit: int = 20,
    ) -> Sequence[ToolEventRecord]:
        """Return recent tool events."""
