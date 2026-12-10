"""Base provider interfaces for local and cloud LLMs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Sequence

from ..memory import MemorySearchHit


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """Normalized prompt request for LLM providers."""

    user_text: str
    preferred_language: str
    session_context: str
    memory_hits: Sequence[MemorySearchHit]
    local_draft: str | None = None
    conversation_mode: str = "chat"


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """Normalized response returned by LLM providers."""

    text: str
    provider_name: str
    model_name: str
    confidence_score: float
    metadata: dict[str, object]


class LLMProvider(ABC):
    """Interface for pluggable LLM backends."""

    provider_name: str

    @abstractmethod
    def generate(self, request: LLMRequest) -> LLMResponse | None:
        """Return a response when the provider is available and succeeds."""
