"""Read-only, current description of Genie's Development window."""

from __future__ import annotations

import re
import threading
import time
from typing import Any


_SCREEN_QUESTION = re.compile(
    r"\b(on (?:the |my )?screen|on (?:the |my )?development (?:window|view)|"
    r"what(?:'s| is) (?:visible|on screen)|what (?:do you see|can you see)|"
    r"which task is selected|selected task|"
    r"(?:which|what) (?:buttons|controls) (?:are )?(?:visible|available|on (?:the )?screen)|"
    r"(?:visible|available) (?:buttons|controls)|"
    r"(?:run|send) button (?:visible|enabled)|(?:visible|enabled) (?:run|send) button)\b",
    re.IGNORECASE,
)
_VISIBLE_BUTTONS_QUESTION = re.compile(r"\bvisible buttons\b|\bbuttons (?:are )?visible\b", re.IGNORECASE)


class DevelopmentScreenContext:
    """Receive QML display state; never expose a UI action to the assistant."""

    def __init__(self, *, max_age_seconds: float = 5.0) -> None:
        self._lock = threading.Lock()
        self._snapshot: dict[str, Any] = {}
        self._updated_at: float | None = None
        self._max_age_seconds = max_age_seconds

    def update(self, snapshot: dict[str, Any]) -> None:
        with self._lock:
            self._snapshot = dict(snapshot)
            self._updated_at = time.monotonic()

    def answer(self, question: str) -> str | None:
        if not _SCREEN_QUESTION.search(question):
            return None
        with self._lock:
            snapshot = dict(self._snapshot)
            updated_at = self._updated_at
        if updated_at is None:
            return "The Development view state feed is unavailable, so I cannot inspect the current view."
        if time.monotonic() - updated_at > self._max_age_seconds:
            return "The Development view state feed is stale, so I cannot confirm the current task or controls."
        if not snapshot.get("visible"):
            return "The Development window is not currently visible, so I cannot inspect its controls."
        if snapshot.get("error"):
            return f"The Development view state feed is unavailable: {snapshot['error']}"
        if snapshot.get("loading"):
            return "The Development view is loading, so I cannot confirm the current task or controls yet."
        lines = ["Development window is visible."]
        if snapshot.get("status"):
            lines.append(f"Status: {snapshot['status']}.")
        selected = snapshot.get("selected_task")
        lines.append(f"Selected task: {selected['title']} ({selected['status']})." if selected else "Selected task: none.")
        tasks = snapshot.get("tasks", [])
        lines.append("Visible task list: " + (
            "; ".join(f"{task['title']} ({task['status']})" for task in tasks) if tasks else "none") + ".")
        visible_buttons_only = bool(_VISIBLE_BUTTONS_QUESTION.search(question))
        controls = snapshot.get("controls", [])
        if visible_buttons_only:
            controls = [control for control in controls if control["visible"]]
        for control in controls:
            lines.append(f"{control['label']}: visible={str(control['visible']).lower()}, "
                         f"enabled={str(control['enabled']).lower()}.")
        if visible_buttons_only and not controls:
            lines.append("Visible buttons: none.")
        if not visible_buttons_only:
            for label in snapshot.get("labels", []):
                lines.append(f"Label: {label}.")
        return "\n".join(lines)
