"""Session context preparation for routing and generation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from ..memory import MemorySearchHit
from ..services.memory_service import AssistantMemoryService


@dataclass(frozen=True, slots=True)
class AssistantContext:
    """Context bundle for one user turn."""

    session_id: str
    recent_turns_text: str
    memory_summary: str


class ContextManager:
    """Prepare recent-session and memory context for routing."""

    def __init__(self, memory_service: AssistantMemoryService) -> None:
        self._memory_service = memory_service

    def build(self, session_id: str, memory_hits: Sequence[MemorySearchHit]) -> AssistantContext:
        recent_turns = self._memory_service.get_session_turns(session_id)[-16:]
        previous_turns: list[str] = []
        if not recent_turns:
            for session in self._memory_service.recent_sessions(limit=8):
                if session.id == session_id or session.metadata.get("conversation_mode") in {"development", "task_queue"}:
                    continue
                turns = self._memory_service.get_session_turns(session.id)
                useful = [turn for turn in turns if turn.speaker == "user"]
                previous_turns.extend(f"{turn.speaker}: {turn.text}" for turn in useful[-4:])
                if len(previous_turns) >= 8:
                    break
        sections = []
        if previous_turns:
            sections.append("Earlier conversations (may be outdated):\n" + "\n".join(previous_turns[:8]))
        if recent_turns:
            sections.append("Current conversation:\n" + "\n".join(
                f"{turn.speaker}: {turn.text}" for turn in recent_turns
            ))
        recent_turns_text = "\n\n".join(sections)
        memory_summary = "\n".join(f"{hit.title}: {hit.content}" for hit in memory_hits[:5])
        return AssistantContext(
            session_id=session_id,
            recent_turns_text=recent_turns_text,
            memory_summary=memory_summary,
        )
