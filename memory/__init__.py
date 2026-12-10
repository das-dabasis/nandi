"""Persistence layer for the standalone genie assistant."""

from .memory_search import MemorySearchEngine, MemorySearchHit
from .repository import AssistantRepository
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
    utc_now,
)
from .sqlite_store import SQLiteAssistantStore, SQLiteAssistantStoreConfig

__all__ = [
    "AssistantRepository",
    "AssistantTaskDraft",
    "AssistantTaskRecord",
    "ConversationSessionDraft",
    "ConversationSessionRecord",
    "ConversationTurnDraft",
    "ConversationTurnRecord",
    "KnowledgeMemoryDraft",
    "KnowledgeMemoryRecord",
    "MemorySearchEngine",
    "MemorySearchHit",
    "ResponseEventDraft",
    "ResponseEventRecord",
    "SQLiteAssistantStore",
    "SQLiteAssistantStoreConfig",
    "ToolEventDraft",
    "ToolEventRecord",
    "utc_now",
]
