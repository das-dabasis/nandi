"""Base action interfaces."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ActionRequest:
    """Normalized action request."""

    session_id: str
    turn_id: str
    user_text: str
    preferred_language: str


@dataclass(frozen=True, slots=True)
class ActionResult:
    """Normalized action result."""

    tool_name: str
    output_text: str
    status: str
    input_payload: dict[str, object]
    output_payload: dict[str, object]


class AssistantAction(ABC):
    """Interface for a pluggable assistant action."""

    tool_name: str

    @abstractmethod
    def supports(self, request: ActionRequest) -> bool:
        """Return whether the action should handle this request."""

    @abstractmethod
    def execute(self, request: ActionRequest) -> ActionResult:
        """Run the action and return a normalized result."""
