"""Write-oriented storage orchestration for the assistant."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Sequence
from uuid import uuid4

from ..memory import (
    AssistantRepository,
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
    utc_now,
)


class AssistantMemoryService:
    """Thin orchestration layer over the assistant repository."""

    def __init__(
        self,
        repository: AssistantRepository,
        *,
        id_factory: Callable[[], str] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._repository = repository
        self._id_factory = id_factory or (lambda: str(uuid4()))
        self._clock = clock or utc_now

    def start_session(self, title: str, metadata: dict[str, object]) -> ConversationSessionRecord:
        return self._repository.create_session(
            self._id_factory(),
            ConversationSessionDraft(title=title, metadata=metadata, started_at=self._clock()),
        )

    def end_session(self, session_id: str) -> None:
        self._repository.end_session(session_id)

    def update_session_title(self, session_id: str, title: str, *, preserve_title: bool = False) -> None:
        self._repository.update_session_title(session_id, title, preserve_title=preserve_title)

    def add_turn(
        self,
        *,
        session_id: str,
        speaker: str,
        text: str,
        language: str,
        turn_index: int,
        source_type: str,
        metadata: dict[str, object],
    ) -> ConversationTurnRecord:
        return self._repository.add_turn(
            self._id_factory(),
            ConversationTurnDraft(
                session_id=session_id,
                speaker=speaker,
                text=text,
                language=language,
                turn_index=turn_index,
                source_type=source_type,
                metadata=metadata,
                created_at=self._clock(),
            ),
        )

    def add_knowledge_memory(self, draft: KnowledgeMemoryDraft) -> KnowledgeMemoryRecord:
        return self._repository.add_knowledge_memory(self._id_factory(), draft)

    def add_response_event(self, draft: ResponseEventDraft) -> ResponseEventRecord:
        return self._repository.add_response_event(self._id_factory(), draft)

    def add_tool_event(self, draft: ToolEventDraft) -> ToolEventRecord:
        return self._repository.add_tool_event(self._id_factory(), draft)

    def recent_sessions(self, limit: int = 20) -> Sequence[ConversationSessionRecord]:
        return self._repository.recent_sessions(limit=limit)

    def get_session(self, session_id: str) -> ConversationSessionRecord | None:
        return self._repository.get_session(session_id)

    def get_session_turns(self, session_id: str) -> Sequence[ConversationTurnRecord]:
        return self._repository.get_session_turns(session_id)
