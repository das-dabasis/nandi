"""Read-oriented search and inspection services."""

from __future__ import annotations

from typing import Sequence

from ..memory import (
    AssistantRepository,
    AssistantTaskRecord,
    ConversationSessionRecord,
    ConversationTurnRecord,
    KnowledgeMemoryRecord,
)


class AssistantSearchService:
    """Read service for sessions, turns, routing events, and memory."""

    def __init__(self, repository: AssistantRepository) -> None:
        self._repository = repository

    def recent_sessions(self, limit: int = 20) -> Sequence[ConversationSessionRecord]:
        return self._repository.recent_sessions(limit=limit)

    def recent_tasks(
        self,
        *,
        limit: int = 20,
        status: str | None = None,
        archived: bool | None = False,
    ) -> Sequence[AssistantTaskRecord]:
        return self._repository.recent_tasks(limit=limit, status=status, archived=archived)

    def get_task(self, task_id: str) -> AssistantTaskRecord | None:
        return self._repository.get_task(task_id)

    def get_session(self, session_id: str):
        return self._repository.get_session(session_id)

    def get_session_turns(self, session_id: str) -> Sequence[ConversationTurnRecord]:
        return self._repository.get_session_turns(session_id)

    def search_turns(
        self,
        text: str,
        *,
        language: str | None = None,
        speaker: str | None = None,
        limit: int = 20,
    ) -> Sequence[ConversationTurnRecord]:
        return self._repository.search_turns(text, language=language, speaker=speaker, limit=limit)

    def search_knowledge(self, text: str, *, limit: int = 20) -> Sequence[KnowledgeMemoryRecord]:
        return self._repository.search_knowledge_memory(text, limit=limit)

    def recent_response_events(self, *, session_id: str | None = None, limit: int = 20):
        return self._repository.recent_response_events(session_id=session_id, limit=limit)

    def recent_tool_events(self, *, session_id: str | None = None, limit: int = 20):
        return self._repository.recent_tool_events(session_id=session_id, limit=limit)
