"""Structured records for sessions, turns, memory, and routing events."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Iterable

ALLOWED_RESPONSE_SOURCES = {
    "memory", "local_llm", "cloud_llm", "tool_action", "hybrid", "evolution",
    "development_inspection", "development_change", "development_history",
    "development_status", "development_cancelled", "development_tasks", "development_screen",
}
ALLOWED_TASK_STATUSES = {"draft", "pending", "running", "completed", "failed", "cancelled"}


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(tz=UTC)


def _normalize_tags(tags: Iterable[str]) -> tuple[str, ...]:
    normalized: list[str] = []
    seen: set[str] = set()
    for raw_tag in tags:
        tag = str(raw_tag).strip()
        if not tag:
            continue
        lowered = tag.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        normalized.append(tag)
    return tuple(normalized)


def _validate_confidence(score: float) -> None:
    if not 0.0 <= float(score) <= 1.0:
        raise ValueError("confidence_score must be between 0.0 and 1.0.")


@dataclass(frozen=True, slots=True)
class ConversationSessionDraft:
    """Input payload for a conversation session."""

    title: str
    metadata: dict[str, object]
    started_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ConversationSessionRecord:
    """Stored conversation session."""

    id: str
    started_at: datetime
    ended_at: datetime | None
    title: str
    metadata: dict[str, object]


@dataclass(frozen=True, slots=True)
class ConversationTurnDraft:
    """Input payload for a conversation turn."""

    session_id: str
    speaker: str
    text: str
    language: str
    turn_index: int
    source_type: str
    metadata: dict[str, object]
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.session_id.strip():
            raise ValueError("session_id must not be empty.")
        if not self.speaker.strip():
            raise ValueError("speaker must not be empty.")
        if not self.text.strip():
            raise ValueError("text must not be empty.")
        if not self.language.strip():
            raise ValueError("language must not be empty.")


@dataclass(frozen=True, slots=True)
class ConversationTurnRecord:
    """Stored conversation turn."""

    id: str
    session_id: str
    speaker: str
    text: str
    language: str
    turn_index: int
    source_type: str
    created_at: datetime
    metadata: dict[str, object]


@dataclass(frozen=True, slots=True)
class AssistantTaskDraft:
    """Input payload for a queued assistant task."""

    title: str
    instructions_text: str
    preferred_language: str
    task_type: str = "structured_prompt"
    metadata: dict[str, object] = field(default_factory=dict)
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.title.strip():
            raise ValueError("title must not be empty.")
        if not self.instructions_text.strip():
            raise ValueError("instructions_text must not be empty.")
        if not self.preferred_language.strip():
            raise ValueError("preferred_language must not be empty.")
        if not self.task_type.strip():
            raise ValueError("task_type must not be empty.")


@dataclass(frozen=True, slots=True)
class AssistantTaskRecord:
    """Stored queued assistant task."""

    id: str
    title: str
    instructions_text: str
    preferred_language: str
    task_type: str
    status: str
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    last_heartbeat_at: datetime | None
    session_id: str | None
    user_turn_id: str | None
    assistant_turn_id: str | None
    result_summary: str
    error_message: str
    metadata: dict[str, object]
    archived_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("id must not be empty.")
        if not self.title.strip():
            raise ValueError("title must not be empty.")
        if not self.instructions_text.strip():
            raise ValueError("instructions_text must not be empty.")
        if not self.preferred_language.strip():
            raise ValueError("preferred_language must not be empty.")
        if not self.task_type.strip():
            raise ValueError("task_type must not be empty.")
        if self.status not in ALLOWED_TASK_STATUSES:
            raise ValueError(f"status must be one of {sorted(ALLOWED_TASK_STATUSES)}.")


@dataclass(frozen=True, slots=True)
class KnowledgeMemoryDraft:
    """Input payload for saved assistant knowledge memory."""

    memory_type: str
    domain: str
    title: str
    content: str
    summary: str
    tags: tuple[str, ...]
    source_type: str
    source_ref: str | None
    importance_score: float = 0.5
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.memory_type.strip():
            raise ValueError("memory_type must not be empty.")
        if not self.domain.strip():
            raise ValueError("domain must not be empty.")
        if not self.title.strip():
            raise ValueError("title must not be empty.")
        if not self.content.strip():
            raise ValueError("content must not be empty.")
        _validate_confidence(self.importance_score)
        object.__setattr__(self, "tags", _normalize_tags(self.tags))


@dataclass(frozen=True, slots=True)
class KnowledgeMemoryRecord:
    """Stored knowledge memory entry."""

    id: str
    memory_type: str
    domain: str
    title: str
    content: str
    summary: str
    tags: tuple[str, ...]
    source_type: str
    source_ref: str | None
    created_at: datetime
    updated_at: datetime
    importance_score: float


@dataclass(frozen=True, slots=True)
class ResponseEventDraft:
    """Input payload for a routing response event."""

    session_id: str
    user_turn_id: str
    assistant_turn_id: str
    response_source: str
    memory_hit_count: int
    local_model_used: str | None
    cloud_model_used: str | None
    tool_used: str | None
    confidence_score: float
    metadata: dict[str, object]
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.response_source not in ALLOWED_RESPONSE_SOURCES:
            raise ValueError(f"response_source must be one of {sorted(ALLOWED_RESPONSE_SOURCES)}.")
        _validate_confidence(self.confidence_score)


@dataclass(frozen=True, slots=True)
class ResponseEventRecord:
    """Stored routing event."""

    id: str
    session_id: str
    user_turn_id: str
    assistant_turn_id: str
    response_source: str
    memory_hit_count: int
    local_model_used: str | None
    cloud_model_used: str | None
    tool_used: str | None
    confidence_score: float
    created_at: datetime
    metadata: dict[str, object]


@dataclass(frozen=True, slots=True)
class ToolEventDraft:
    """Input payload for a tool execution event."""

    session_id: str
    turn_id: str
    tool_name: str
    input_payload: dict[str, object]
    output_payload: dict[str, object]
    status: str
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.tool_name.strip():
            raise ValueError("tool_name must not be empty.")
        if not self.status.strip():
            raise ValueError("status must not be empty.")


@dataclass(frozen=True, slots=True)
class ToolEventRecord:
    """Stored tool execution event."""

    id: str
    session_id: str
    turn_id: str
    tool_name: str
    input_payload: dict[str, object]
    output_payload: dict[str, object]
    status: str
    created_at: datetime
