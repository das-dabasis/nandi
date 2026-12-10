"""Action router for assistant tools."""

from __future__ import annotations

from typing import Iterable

from .base_action import ActionRequest, ActionResult, AssistantAction


class ActionRouter:
    """Select and execute the first matching action."""

    def __init__(self, actions: Iterable[AssistantAction]) -> None:
        self._actions = tuple(actions)

    def run(self, request: ActionRequest) -> ActionResult | None:
        for action in self._actions:
            if action.supports(request):
                return action.execute(request)
        return None
