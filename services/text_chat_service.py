"""Synchronous typed chat service for the standalone assistant."""

from __future__ import annotations

from dataclasses import dataclass
import threading
from typing import TYPE_CHECKING

from ..conversation.orchestrator import TurnOrchestrator
from ..stt import normalize_language_choice
from ..text_quality import contains_bengali_script
from .memory_service import AssistantMemoryService

if TYPE_CHECKING:
    from ..development.coordinator import ActivityCallback


@dataclass(frozen=True, slots=True)
class TextChatResult:
    """Stored artifacts from one typed user/assistant exchange."""

    session_id: str
    user_turn: object
    assistant_turn: object
    response_source: str
    answer_text: str
    created_new_session: bool
    development_success: bool | None = None


class TextChatService:
    """Send typed messages through the existing assistant orchestration stack."""

    def __init__(
        self,
        *,
        memory_service: AssistantMemoryService,
        orchestrator: TurnOrchestrator,
        default_session_title: str = "Typed chat",
    ) -> None:
        self._memory_service = memory_service
        self._orchestrator = orchestrator
        self._default_session_title = default_session_title
        self._lock = threading.Lock()

    def send_message(
        self,
        *,
        text: str,
        language_preference: str | None,
        session_id: str | None = None,
        session_title: str | None = None,
        session_metadata: dict[str, object] | None = None,
        user_source_type: str = "text",
        development_mode: bool = False,
        project_id: str | None = None,
        on_development_event: ActivityCallback | None = None,
        cancel_event: threading.Event | None = None,
        model_mode: str | None = None,
    ) -> TextChatResult:
        message = text.strip()
        if not message:
            raise ValueError("Chat message cannot be empty.")

        language = _resolve_text_chat_language(message, language_preference)
        with self._lock:
            active_session_id = session_id
            created_new_session = False

            if development_mode and active_session_id is not None and project_id is not None:
                existing = self._memory_service.get_session(active_session_id)
                if existing is None or existing.metadata.get("project_id", "genie") != project_id:
                    raise ValueError("Development session belongs to a different project.")

            if active_session_id is None:
                metadata = {
                    "conversation_mode": "development" if development_mode else "text",
                    "language_preference": language,
                }
                if session_metadata:
                    metadata.update(session_metadata)
                if development_mode:
                    metadata["project_id"] = project_id or "genie"
                if session_title is not None and session_title.strip():
                    metadata.setdefault("preserve_title", True)
                session = self._memory_service.start_session(
                    (session_title or self._default_session_title).strip() or self._default_session_title,
                    metadata=metadata,
                )
                active_session_id = session.id
                created_new_session = True

            result = self._orchestrator.process_user_turn(
                session_id=active_session_id,
                user_text=message,
                language=language,
                user_source_type=user_source_type,
                development_mode=development_mode,
                on_development_event=on_development_event,
                cancel_event=cancel_event,
                model_mode=model_mode,
            )
            return TextChatResult(
                session_id=result.session_id,
                user_turn=result.user_turn,
                assistant_turn=result.assistant_turn,
                response_source=result.response_source,
                answer_text=result.answer_text,
                created_new_session=created_new_session,
                development_success=(result.response_event.metadata.get('success')
                                     if result.response_source.startswith('development_') else None),
            )

    def end_session(self, session_id: str | None) -> None:
        if session_id is None:
            return
        self._memory_service.end_session(session_id)


def _resolve_text_chat_language(text: str, language_preference: str | None) -> str:
    normalized = normalize_language_choice(language_preference)
    if normalized is not None:
        return normalized
    return "bn" if contains_bengali_script(text) else "en"
